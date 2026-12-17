"""What `gc` may take from the orchestra work folder: run files orchestra made, of closed runs only.

Open runs, kept runs, runs naming an issue that is not confirmed closed and files orchestra did not make are never
offered. The run's record files (run, ledger, roster, decisions, handoff, notes, summary) always stay.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path

from . import reclaim, statuses, store

OLD_AFTER_SECONDS = 90 * 24 * 60 * 60
SCRAP_AFTER_SECONDS = 24 * 60 * 60
KEEP_FILE_NAME = "keep"
SUMMARY_FILE_NAME = "summary.md"
SCRAP_SUFFIXES = (".tmp", ".lock")
# Made by orchestra for a run and of no use once the run is old
OLD_RUN_NAMES = ("checkpoints", "jobs", "files", "messages.json", "inbox.json", "watcher.json", "succession.json",
                 "stop.json", "run.json.bak", "ledger.json.bak", "roster.json.bak")
OLD_RUN_PATTERNS = ("successor_*.md",)
RECORD_NAMES = ("run.json", "ledger.json", "roster.json", "decisions.json", "decisions.md", "handoff.md", "notes.json",
                SUMMARY_FILE_NAME, KEEP_FILE_NAME, "closed")
FINISHED_STATUSES = (statuses.STATUS_VERIFIED, statuses.STATUS_CANCELLED, statuses.STATUS_SPLIT, statuses.STATUS_FAILED)
ISSUE_PATTERN = re.compile(r"(?:issues/|(?<![\w&])#)(\d+)")

SCRAP_REASON = "temporary or lock file of a closed run, older than 24 h"
OLD_REASON = "made for a run that was closed more than 90 days ago; a summary.md is written first"
FOREIGN_REASON = "not made by orchestra: listed only"
NO_RECORD_REASON = "run folder with no readable run.json: listed only"


def survey(root: Path, closed_issues: set[int]) -> dict:
    """{offered, listed_only, skipped}"""
    found = {"offered": [], "listed_only": [], "skipped": []}
    for project in sorted(path for path in root.glob("*") if path.is_dir() and not path.is_symlink()):
        for entry in project.glob("*"):
            if entry.name != store.RUNS_FOLDER_NAME and not _is_own_project_file(entry):
                found["listed_only"].append(reclaim.item(entry, root, FOREIGN_REASON))
        for run in sorted((project / store.RUNS_FOLDER_NAME).glob("*")):
            if run.is_dir() and not run.is_symlink():
                _survey_run(run, root, closed_issues, found)
    return found


def closed_seconds_ago(run: Path) -> float | None:
    """None for an open run and for one whose record cannot be read"""
    closed_at = store.closed_at_of(run)
    if closed_at is None:
        return None
    try:
        return time.time() - datetime.fromisoformat(closed_at).timestamp()
    except ValueError:
        return None


def _is_own_project_file(entry: Path) -> bool:
    return entry.name == store.CURRENT_FILE_NAME or entry.suffix in SCRAP_SUFFIXES


def _survey_run(run: Path, root: Path, closed_issues: set[int], found: dict) -> None:
    name = run.relative_to(root).as_posix()
    if os.path.lexists(run / KEEP_FILE_NAME):
        found["skipped"].append({"path": name, "why": "kept_by_the_user"})
        return
    try:
        record = store.read_json(run / store.RUN_FILE_NAME, {})
        ledger = store.read_json(run / store.LEDGER_FILE_NAME, {})
    except store.StoreError:
        record, ledger = {}, {}
    if not record:
        found["listed_only"].append(reclaim.item(run, root, NO_RECORD_REASON))
        return
    age = closed_seconds_ago(run)
    if age is None:
        found["skipped"].append({"path": name, "why": "run_open"})
        return
    old_reason = _why_not_old(record, ledger, age, closed_issues)
    if old_reason:
        found["skipped"].append({"path": name, "why": old_reason})
    for entry in sorted(run.iterdir()):
        is_scrap = entry.suffix in SCRAP_SUFFIXES and time.time() - entry.lstat().st_mtime >= SCRAP_AFTER_SECONDS
        is_old_kind = entry.name in OLD_RUN_NAMES or any(entry.match(pattern) for pattern in OLD_RUN_PATTERNS)
        if is_scrap:
            found["offered"].append(reclaim.item(entry, root, SCRAP_REASON))
        elif is_old_kind and not old_reason:
            found["offered"].append(reclaim.item(entry, root, OLD_REASON))
        elif not is_old_kind and entry.name not in RECORD_NAMES and entry.suffix not in SCRAP_SUFFIXES:
            found["listed_only"].append(reclaim.item(entry, root, FOREIGN_REASON))


def _why_not_old(record: dict, ledger: dict, age: float, closed_issues: set[int]) -> str | None:
    """"" never: None means the old-run files may go"""
    if age < OLD_AFTER_SECONDS:
        return "closed_less_than_90_days_ago"
    tasks = ledger.get("tasks") or []
    if any(task.get("status") not in FINISHED_STATUSES for task in tasks):
        return "has_unfinished_tasks"
    texts = [str(record.get("goal") or "")] + [str(task.get("title") or "") for task in tasks]
    unconfirmed = sorted({int(number) for text in texts for number in ISSUE_PATTERN.findall(text)} - closed_issues)
    if unconfirmed:
        return "issues_not_confirmed_closed: " + ", ".join(str(number) for number in unconfirmed)
    return None


def write_summary(run: Path) -> None:
    """One file that keeps goal, tasks and decisions; an existing one is left as it is"""
    target = run / SUMMARY_FILE_NAME
    if target.exists():
        return
    record = store.read_json(run / store.RUN_FILE_NAME, {})
    tasks = store.read_json(run / store.LEDGER_FILE_NAME, {}).get("tasks") or []
    lines = [f"# {record.get('goal') or record.get('run_id')}", "",
             f"Run {record.get('run_id')}, created {record.get('created_at')}, closed {record.get('closed_at')}.", "", "## Tasks", ""]
    lines += [f"- {task.get('id')} [{task.get('status')}] {task.get('title')}" for task in tasks] or ["- none"]
    decisions = run / "decisions.md"
    if decisions.is_file():
        lines += ["", decisions.read_text(encoding="utf-8", errors="replace").strip()]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
