"""`find` — every run of this computer that is not closed (open, old, damaged): who leads, why it stands still, and the way back"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from . import roster, run_lookup, seat, store, watcher
from .defaults import LEAD_ROLE_NAME

# Way back into a lead session by runtime; {agent} is its id there
RESUME_BY_RUNTIME = {True: "open agent {agent} in that app", False: "resume session {session}"}


def describe(record: run_lookup.RunRecord) -> dict:
    """One row; a run whose run.json cannot be read is shown with its state only, never skipped"""
    project_key, run = record.project, record.path
    row = {"run_id": record.run_id, "name": record.name, "project": project_key, "state": record.state}
    if record.state == run_lookup.STATE_DAMAGED:
        return {**row, "goal": None, "lead": None, "last_change": None, "root": "", "stands_still": None, "way_back": []}
    holder = seat.holder_entry(run)
    lead = roster.agent_by_id(run, holder["agent_id"]) if holder else None
    state = store.read_json(watcher.state_path(run), {})
    stopped = [entry for entry in state.get("waiting") or [] if entry.get("who") == LEAD_ROLE_NAME]
    changed = max((path.stat().st_mtime for path in run.glob("*.json") if path.name != watcher.STATE_FILE_NAME), default=0)
    ways = [f"take over: orchestra_cli.py lead take --force --run {record.label}"]
    if lead is not None:
        is_in_app = bool(lead.runtime_ref) or lead.agent_id != lead.session_id
        ways.insert(0, RESUME_BY_RUNTIME[is_in_app].format(agent=lead.runtime_ref or lead.agent_id, session=lead.session_id))
    return {**row, "root": str(store.root_of(run) or ""), "goal": record.goal,
            "lead": None if lead is None else f"{lead.runtime} / {lead.profile or '?'}",
            "last_change": time.strftime("%m-%d %H:%M", time.localtime(changed)) if changed else None,
            "stands_still": _why_still(state, stopped), "way_back": ways}


def _why_still(state: dict, stopped: list):
    if stopped:
        return f"the lead is at the usage limit of {stopped[0]['profile']}, woken after the reset"
    return state.get("stopped_why")


def cmd_find(args) -> dict:
    rows = [describe(record) for record in sorted(run_lookup.all_runs(), key=lambda record: record.run_id, reverse=True)]
    lines = [f"{row['run_id']} {row['project']}: {row['goal'] or '-'} | lead {row['lead'] or 'none'} | {row['last_change']}"
             + (f" | {row['stands_still']}" if row["stands_still"] else "") for row in rows]
    return {"ok": True, "code": "ok", "summary": "\n".join(lines) or "no open run on this computer", "runs": rows, "next": None}


def register(commands, common: argparse.ArgumentParser) -> None:
    find = commands.add_parser("find", parents=[common], help="every run of this computer that is not closed (open, old, damaged) and the way back into it")
    find.set_defaults(handler=cmd_find)
