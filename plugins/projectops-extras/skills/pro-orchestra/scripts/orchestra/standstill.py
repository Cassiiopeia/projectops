"""What stands still in a run, in one short block for lead take and status: task owners the app closed, each lock of the
run with its holder, queue and waiting time, and failed or interrupted tasks nobody resumed
"""
from __future__ import annotations

import time
from pathlib import Path

from . import app_state, computer_locks, ledger, leases, priority, statuses

# Most entries one line names; the rest is counted
NAMES_SHOWN = 8


def lines(run: Path) -> list:
    """One line per thing that stands still; [] when nothing does"""
    tasks = ledger.list_tasks(run)
    return [*_owner_lines(run, tasks), *_lock_lines(run), *_stopped_lines(tasks)]


def _owner_lines(run: Path, tasks: list) -> list:
    held = {task["id"]: task["agent_id"] for task in tasks
            if task["status"] in statuses.ACTIVE_STATUSES and task.get("agent_id") and not task.get("machine")}
    ended = app_state.ended_ids(run, set(held.values()))
    closed = app_state.closed_ids(run, set(held.values()))
    found = []
    for label, ids in (("Owner gone", ended), ("Owner session closed (resumable)", closed)):
        named = [f"{task_id} ({agent_id})" for task_id, agent_id in held.items() if agent_id in ids]
        if named:
            found.append(f"{label}: {_listed(named)}")
    return found


def _lock_lines(run: Path) -> list:
    """Locks this run holds or waits for"""
    waiting = computer_locks.waiting_rows(lambda entry: priority.agent_rank(entry["project"], entry["run_id"],
                                                                            entry["agent_id"]))
    found = []
    for record in computer_locks.held():
        queue = waiting.get(record["name"], [])
        if record["run_id"] != run.name and not any(entry["run_id"] == run.name for entry in queue):
            continue
        held_minutes = int((time.time() - record["held_from"]) // 60) if record.get("held_from") else None
        line = f"Lock {record['name']}: {record['agent_id']}" + ("" if held_minutes is None else f" for {held_minutes} min")
        if queue:
            line += "; waiting " + _listed([f"{entry['agent_id']} {_minutes_since(entry['since'])} min" for entry in queue])
        found.append(line)
    return [*found, *_left_wait_lines(run)]


def _left_wait_lines(run: Path) -> list:
    """Places this run keeps in a queue while nobody waits on them (the wait ran out of time): status only, nobody is woken"""
    idle = [f"{name} {entry['agent_id']}" for name, entry in computer_locks.unwatched_places(run.name)]
    return [f"Place kept, not waiting: {_listed(idle)}"] if idle else []


def queue_lines() -> list:
    """Tasks waiting per lock on this computer, read before dispatching; [] when nothing waits"""
    waiting = computer_locks.waiting_rows()
    counts = [f"{name} {len(queue)}" for name, queue in sorted(waiting.items()) if queue]
    if not counts:
        return []
    return [f"Waiting per lock: {_listed(counts)}; prefer tasks that need none of these while a queue exists"]


def _stopped_lines(tasks: list) -> list:
    named = [f"{task['id']} {task['status']}" for task in tasks
             if task["status"] in (statuses.STATUS_FAILED, statuses.STATUS_INTERRUPTED)]
    return [f"Not resumed: {_listed(named)}"] if named else []


def _minutes_since(text: str) -> int:
    moment = leases.parse_timestamp(text)
    return int((time.time() - moment.timestamp()) // 60) if moment else 0


def _listed(names: list) -> str:
    more = len(names) - NAMES_SHOWN
    return ", ".join(names[:NAMES_SHOWN]) + (f" and {more} more" if more > 0 else "")
