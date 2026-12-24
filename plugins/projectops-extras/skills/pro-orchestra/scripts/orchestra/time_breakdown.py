"""Where each open task's time goes: worked, waiting for a device or build slot, for the lead, for the owner,
and what most of the waiting is for right now
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from . import computer_locks, decisions, inbox, statuses, task_clock
from .leases import parse_timestamp

CAUSES = ("device", "lead", "owner")
# Statuses where the worker has handed something in and only the lead can move the task on
LEAD_TURN_STATUSES = (statuses.STATUS_REPORTED, statuses.STATUS_DESIGNED)


def per_task(run: Path, tasks: list) -> dict:
    """task id > (minutes per kind, minutes per cause of what it waits for right now) for every open task"""
    open_tasks = [task for task in tasks
                  if task.get("status") not in (statuses.STATUS_VERIFIED, statuses.STATUS_CANCELLED)]
    questions = [entry for entry in inbox.entries(run) if entry.get("kind") == "question"]
    asked = decisions.list_all_decisions(run)
    found = {}
    for task in open_tasks:
        now = dict.fromkeys(CAUSES, 0.0)
        past = dict.fromkeys(CAUSES, 0.0)
        past["device"] = task.get("device_wait_seconds", 0)
        if task.get("status") in statuses.ACTIVE_STATUSES and task.get("agent_id"):
            now["device"] = max((time.time() - since for _, since in computer_locks.waiting_of(run.name, task["agent_id"])),
                                default=0)
        past["lead"] = task.get("lead_wait_seconds", 0)
        if task.get("status") in LEAD_TURN_STATUSES:
            now["lead"] = _seconds((task.get("clock") or {}).get("handed_at"))
        for entry in questions:
            if entry.get("task") != task["id"]:
                continue
            ended_at = entry.get("answered_at") or entry.get("handled_at")
            if ended_at:
                past["lead"] += _seconds(entry.get("time"), ended_at)
            else:
                now["lead"] = max(now["lead"], _seconds(entry.get("time")))
        for entry in asked:
            if entry.get("task_id") != task["id"]:
                continue
            if entry.get("status") == decisions.STATUS_OPEN:
                now["owner"] = max(now["owner"], _seconds(entry.get("created_at")))
            else:
                past["owner"] += _seconds(entry.get("created_at"), entry.get("answered_at"))
        # The clock runs on while the worker queues for a lock, so that time is not work
        worked = max(0, task_clock.used_seconds(task) - past["device"] - now["device"])
        minutes = {"worked": int(worked // 60), **{cause: int((past[cause] + now[cause]) // 60) for cause in CAUSES}}
        found[task["id"]] = (minutes, {cause: int(now[cause] // 60) for cause in CAUSES if now[cause] > 0})
    return found


def lines(found: dict) -> list:
    """The largest cause of waiting now, then one line per open task that has any time"""
    totals = {cause: [(task_id, now[cause]) for task_id, (_, now) in found.items() if cause in now] for cause in CAUSES}
    waiting = [(sum(minutes for _, minutes in rows), cause, rows) for cause, rows in totals.items() if rows]
    result = []
    if waiting:
        total, cause, rows = max(waiting, key=lambda row: row[0])
        result.append(f"Waiting now, most for the {cause}: {total} min ({', '.join(task_id for task_id, _ in rows)})")
    for task_id, (minutes, _) in found.items():
        if any(minutes.values()):
            result.append(f"{task_id}: " + " · ".join(f"{kind} {value}" for kind, value in minutes.items()) + " min")
    return result


def _seconds(started_at, ended_at=None) -> float:
    start = parse_timestamp(started_at)
    if start is None:
        return 0.0
    end = parse_timestamp(ended_at) or datetime.now(timezone.utc)
    return max(0.0, (end - start).total_seconds())
