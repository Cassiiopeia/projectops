"""`find` — every open run on this computer: who leads, why it stands still, and the way back"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from . import roster, seat, store, watcher
from .defaults import LEAD_ROLE_NAME

# Way back into a lead session by runtime; {agent} is its id there
RESUME_BY_RUNTIME = {True: "open agent {agent} in that app", False: "resume session {session}"}


def open_runs() -> list:
    """(project key, run folder) of every run that was not closed, newest first"""
    base = store.work_dir(store.SKILL_FOLDER_NAME, should_migrate=False)
    runs = [(folder.parent.parent.name, folder) for folder in base.glob(f"*/{store.RUNS_FOLDER_NAME}/*")
            if folder.is_dir() and store.closed_at_of(folder) is None]
    return sorted(runs, key=lambda item: item[1].name, reverse=True)


def describe(project_key: str, run: Path) -> dict:
    holder = seat.holder_entry(run)
    lead = roster.agent_by_id(run, holder["agent_id"]) if holder else None
    state = store.read_json(watcher.state_path(run), {})
    stopped = [entry for entry in state.get("waiting") or [] if entry.get("who") == LEAD_ROLE_NAME]
    changed = max((path.stat().st_mtime for path in run.glob("*.json") if path.name != watcher.STATE_FILE_NAME), default=0)
    ways = [f"take over: orchestra_cli.py lead take --force --run {run.name}"]
    if lead is not None:
        is_in_app = bool(lead.runtime_ref) or lead.agent_id != lead.session_id
        ways.insert(0, RESUME_BY_RUNTIME[is_in_app].format(agent=lead.runtime_ref or lead.agent_id, session=lead.session_id))
    return {"run_id": run.name, "project": project_key, "root": str(store.root_of(run) or ""),
            "goal": store.read_json(run / store.RUN_FILE_NAME, {}).get("goal"),
            "lead": None if lead is None else f"{lead.runtime} / {lead.profile or '?'}",
            "last_change": time.strftime("%m-%d %H:%M", time.localtime(changed)) if changed else None,
            "stands_still": _why_still(state, stopped), "way_back": ways}


def _why_still(state: dict, stopped: list):
    if stopped:
        return f"the lead is at the usage limit of {stopped[0]['profile']}, woken after the reset"
    return state.get("stopped_why")


def cmd_find(args) -> dict:
    rows = [describe(key, run) for key, run in open_runs()]
    lines = [f"{row['run_id']} {row['project']}: {row['goal'] or '-'} | lead {row['lead'] or 'none'} | {row['last_change']}"
             + (f" | {row['stands_still']}" if row["stands_still"] else "") for row in rows]
    return {"ok": True, "code": "ok", "summary": "\n".join(lines) or "no open run on this computer", "runs": rows, "next": None}


def register(commands, common: argparse.ArgumentParser) -> None:
    find = commands.add_parser("find", parents=[common], help="every open run on this computer and the way back into it")
    find.set_defaults(handler=cmd_find)
