"""Which run a command means, with several leads and runs on one computer: never the newest, never a guess
The open list is read from every run.json (nothing to keep in step): open = "open": true and no closed_at; a run made
before that key counts as open only while current.json names it. A run.json that cannot be read is damaged, never skipped
"""
from __future__ import annotations

import contextlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from . import roster, store
from .projectops_paths import work_dir

STATE_OPEN = "open"
STATE_OLD = "old"          # not closed, but from before "open" and no current.json names it
STATE_DAMAGED = "damaged"  # run.json cannot be read, so its state is unknown
NAME_KEY = "name"
OPEN_KEY = "open"
PORTFOLIO_KEY = "portfolio"
PROJECTS_KEY = "projects"
# A closed run never opens again, so an empty marker spares reading its run.json on every later lookup
CLOSED_MARKER_NAME = "closed"
# Lock of "which names are taken": held while a run is created
NAMES_LOCK_NAME = "run-names"
# Seconds to wait for another run's busy roster
LOCK_SECONDS = 2
# Commands that only read: they may take the project run although a portfolio run lists the project too
READING_COMMANDS = ("status", "effective", "metrics", "whois")


@dataclass(frozen=True)
class RunRecord:
    project: str
    run_id: str
    path: Path
    state: str
    name: Optional[str] = None
    goal: Optional[str] = None
    created_at: Optional[str] = None
    is_portfolio: bool = False
    listed_projects: tuple = ()

    @property
    def label(self) -> str:
        return self.name or self.run_id


@dataclass(frozen=True)
class Lookup:
    record: Optional[RunRecord] = None
    candidates: tuple = ()           # two or more: the caller has to say which one
    other: Optional[RunRecord] = None  # a portfolio run that lists the project too (reading commands name it)


def runs_of(project_key: str) -> list:
    """Every run of a project that is open, old or damaged (closed runs are left out)"""
    return _runs_in(os.path.join(str(work_dir(store.SKILL_FOLDER_NAME, should_migrate=False)), project_key), project_key)


def _runs_in(project_folder: str, project_key: str) -> list:
    """Plain string paths: this runs on every tool call (the hook), and closed runs cost one existence check each"""
    runs_folder = os.path.join(project_folder, store.RUNS_FOLDER_NAME)
    try:
        with os.scandir(runs_folder) as entries:
            open_ids = sorted(entry.name for entry in entries
                              if entry.is_dir() and not os.path.exists(os.path.join(entry.path, CLOSED_MARKER_NAME)))
    except OSError:
        return []
    if not open_ids:
        return []
    try:
        pointed = store.current_run_id(project_key)
    except (store.StoreError, ValueError):
        pointed = None
    records = (_record(project_key, run_id, Path(runs_folder, run_id), pointed) for run_id in open_ids)
    return [record for record in records if record]


def _record(project_key: str, run_id: str, path: Path, pointed: Optional[str]) -> Optional[RunRecord]:
    try:
        meta = store.read_json(path / store.RUN_FILE_NAME, {})
    except (store.StoreError, OSError):
        return RunRecord(project_key, run_id, path, STATE_DAMAGED)
    if meta.get(store.CLOSED_AT_KEY):
        with contextlib.suppress(OSError):
            (path / CLOSED_MARKER_NAME).touch()
        return None
    is_open = meta.get(OPEN_KEY) is True or run_id == pointed
    listed = meta.get(PROJECTS_KEY)
    return RunRecord(project_key, run_id, path, STATE_OPEN if is_open else STATE_OLD, meta.get(NAME_KEY), meta.get("goal"),
                     meta.get("created_at"), meta.get(PORTFOLIO_KEY) is True,
                     tuple(listed) if isinstance(listed, dict) else ())


def all_runs() -> list:
    try:
        with os.scandir(work_dir(store.SKILL_FOLDER_NAME, should_migrate=False)) as entries:
            folders = sorted((entry.name, entry.path) for entry in entries if entry.is_dir() and not entry.name.startswith("."))
    except OSError:
        return []
    return [record for key, path in folders for record in _runs_in(path, key)]


def open_runs(records: Optional[list] = None) -> list:
    return [record for record in (all_runs() if records is None else records) if record.state == STATE_OPEN]


def find(run_ref: Optional[str], project_key: str, caller_ids: Sequence[str], is_reading: bool) -> Lookup:
    """--run (name or id) > the one open run that knows the caller > this folder's project run > the portfolio listing it"""
    records = all_runs()
    if run_ref:
        matches = [record for record in records if record.run_id == run_ref]
        matches = matches or [record for record in open_runs(records) if record.name == run_ref]
        if matches:
            return Lookup(matches[0])
        path = store.project_keys_with_run(run_ref)  # a closed run, asked for by id
        if len(path) == 1:
            return Lookup(RunRecord(path[0], run_ref, store.run_dir(path[0], run_ref), "closed"))
        return Lookup()
    opened = open_runs(records)
    known = [record for record in opened if _knows(record, caller_ids)]
    if len(known) == 1:
        return Lookup(known[0])
    if known:
        return Lookup(candidates=tuple(known))
    own = [record for record in opened if record.project == project_key and not record.is_portfolio]
    portfolios = [record for record in opened if record.is_portfolio and project_key in record.listed_projects]
    if len(own) > 1:
        return Lookup(candidates=(*own, *portfolios))
    if own:
        if portfolios and not is_reading:
            return Lookup(candidates=(*own, *portfolios))
        return Lookup(own[0], other=portfolios[0] if portfolios else None)
    if len(portfolios) == 1:
        return Lookup(portfolios[0])
    return Lookup(candidates=tuple(portfolios))


def _knows(record: RunRecord, caller_ids: Sequence[str]) -> bool:
    """The run's roster binds one of the caller's session or agent ids"""
    for caller_id in caller_ids:
        try:
            if (roster.resolve_session(record.path, caller_id, LOCK_SECONDS)
                    or roster.agent_by_id(record.path, caller_id)):
                return True
        except (store.LockTimeoutError, store.StoreError, OSError):
            continue
    return False


def names_lock():
    return store.locked(work_dir(store.SKILL_FOLDER_NAME, should_migrate=False) / NAMES_LOCK_NAME)


def free_name(base: str) -> str:
    """A short name no open run has: elum, then elum-2 (call under names_lock)"""
    stem = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:24] or "run"
    taken = {record.name for record in open_runs()}
    name, number = stem, 1
    while name in taken:
        number += 1
        name = f"{stem}-{number}"
    return name
