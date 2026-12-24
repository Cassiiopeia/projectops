"""Task priority, set by the lead (also for the owner) at any time: the lock queue and dispatch follow it
Equal priority stays first come, first served; nothing is ordered by how long it takes
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from . import ledger, statuses, store
from .refusal import Refusal

# First is served first
LEVELS = ("urgent", "high", "normal", "low")
DEFAULT_LEVEL = "normal"


def level_of(task: dict) -> str:
    return task.get("priority") if task.get("priority") in LEVELS else DEFAULT_LEVEL


def rank(task: dict) -> int:
    return LEVELS.index(level_of(task))


def agent_rank(project: str, run_id: str, agent_id: str) -> int:
    """The highest priority among the tasks this agent holds; with none held, among its reported ones (a follow-up runs)
    Cancelled, failed and verified tasks give no rank. normal when nothing counts
    """
    tasks = [task for task in ledger.list_tasks(store.run_dir(project, run_id)) if task.get("agent_id") == agent_id]
    working = ([task for task in tasks if task["status"] in statuses.HELD_STATUSES]
               or [task for task in tasks if task["status"] == statuses.STATUS_REPORTED])
    return min((rank(task) for task in working), default=LEVELS.index(DEFAULT_LEVEL))


def set_level(run: Path, task_id: str, level: str) -> Union[dict, Refusal]:
    if level not in LEVELS:
        return Refusal("bad_args", {"priority": str(level), "levels": list(LEVELS)})
    return ledger.set_priority(run, task_id, level)
