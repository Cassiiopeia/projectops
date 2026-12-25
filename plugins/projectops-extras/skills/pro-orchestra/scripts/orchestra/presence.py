"""Which active tasks have a worker that ended without reporting, as each runtime's own list says
Read once at lead take; a later watch can call ended_workers the same way. A runtime that cannot be asked gives unknown
"""
from __future__ import annotations

from pathlib import Path

from . import ledger, roster, runtimes

ENDED = "ended"
UNKNOWN = "unknown"


def in_process_tasks(run: Path) -> list:
    """Ids of held tasks whose worker runs inside its lead's session, so another lead session cannot reach it"""
    found = []
    for task in ledger.list_tasks(Path(run)):
        if task.get("status") not in ledger.HELD_STATUSES:
            continue
        entry = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
        runtime = runtimes.get((entry.runtime if entry else None) or task.get("runtime") or "")
        if runtime is not None and not runtime.is_separate_session:
            found.append(task["id"])
    return found


def ended_workers(run: Path) -> dict:
    """{task id: ended | unknown} for claimed and running tasks; a task whose worker is alive is left out"""
    states_by_runtime: dict = {}
    found = {}
    for task in ledger.list_tasks(Path(run)):
        if task.get("status") not in ledger.HELD_STATUSES:
            continue
        entry = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
        runtime = runtimes.get((entry.runtime if entry else None) or task.get("runtime") or "")
        # An in-process worker lives inside its lead's session: no list shows it
        if runtime is None or not runtime.is_separate_session or task.get("machine"):
            found[task["id"]] = UNKNOWN
            continue
        if runtime.name not in states_by_runtime:
            states_by_runtime[runtime.name] = runtime.live_states()
        states = states_by_runtime[runtime.name]
        ref = (entry.runtime_ref if entry else None) or task.get("agent_id")
        # Not in the list: another computer or another home of the app, so nothing is known
        if states is None or ref not in states:
            found[task["id"]] = UNKNOWN
        elif not states[ref]:
            found[task["id"]] = ENDED
    return found
