"""What an open owner question holds up: tasks behind it and phones or other locks its worker keeps while others wait
decide digest puts the questions that hold up the most first
"""
from __future__ import annotations

from pathlib import Path

from . import computer_locks, ledger, statuses


def blocked_by(run: Path, decision: dict) -> dict:
    """{tasks: ids waiting for the question's task, locks: names its worker holds with others waiting}"""
    tasks = ledger.list_tasks(run)
    task = next((entry for entry in tasks if entry["id"] == decision.get("task_id")), None)
    if task is None:
        return {"tasks": [], "locks": []}
    behind = _dependants(tasks, task["id"])
    queues = computer_locks.queues()
    locks = [name for name in computer_locks.held_by(run.name, task["agent_id"]) if queues.get(name)] \
        if task.get("agent_id") else []
    return {"tasks": behind, "locks": locks}


def ordered(run: Path, decisions: list) -> list:
    """Each with `blocks`; a blocked lock first, then the more tasks behind it, else the order they were asked"""
    rows = [{**decision, "blocks": blocked_by(run, decision)} for decision in decisions]
    return sorted(rows, key=lambda row: (-len(row["blocks"]["locks"]), -len(row["blocks"]["tasks"])))


def words(blocks: dict) -> str:
    """" · blocks: ..." for the summary line; "" when nothing waits"""
    named = [*blocks["locks"], *blocks["tasks"]]
    return f" · blocks: {', '.join(named)}" if named else ""


def _dependants(tasks: list, task_id: str) -> list:
    """Unfinished tasks that wait for this one, directly or through another"""
    found: list = []
    frontier = {task_id}
    while frontier:
        next_ids = {entry["id"] for entry in tasks if frontier & set(entry.get("depends_on") or [])
                    and entry["id"] not in found and entry["status"] not in (statuses.STATUS_VERIFIED, statuses.STATUS_CANCELLED)}
        found += sorted(next_ids)
        frontier = next_ids
    return found
