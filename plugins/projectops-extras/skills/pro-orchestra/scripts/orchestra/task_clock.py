"""Running time of a task against its minutes: only time between signs of life counts
A worker that is paused, stopped or at a usage limit sends no heartbeat, so at most one lease of that silence is counted
"""
from __future__ import annotations

from datetime import datetime, timezone

from .leases import now_text, parse_timestamp


def start(task: dict, lease_minutes: float) -> None:
    """The worker begins or goes on (claim, return, approve)"""
    clock = task.get("clock") or {}
    handed_at = parse_timestamp(clock.get("handed_at"))
    if handed_at is not None:
        waited = (datetime.now(timezone.utc) - handed_at).total_seconds()
        task["lead_wait_seconds"] = round(task.get("lead_wait_seconds", 0) + max(0, waited), 1)
    task["clock"] = {"seconds": clock.get("seconds", 0), "since": now_text(), "window": lease_minutes}


def beat(task: dict, lease_minutes: float) -> None:
    """A heartbeat: count the time since the last sign of life"""
    task["clock"] = {"seconds": used_seconds(task), "since": now_text(), "window": lease_minutes}


def stop(task: dict) -> None:
    """The worker handed something in or lost the task; a ledger without a clock stays without one"""
    if task.get("clock"):
        task["clock"] = {**task["clock"], "seconds": used_seconds(task), "since": None, "handed_at": now_text()}


def used_seconds(task: dict) -> float:
    clock = task.get("clock") or {}
    since = parse_timestamp(clock.get("since"))
    seconds = clock.get("seconds", 0)
    if since is not None:
        gone = (datetime.now(timezone.utc) - since).total_seconds()
        seconds += max(0, min(gone, clock.get("window", 0) * 60))
    return round(seconds, 1)


def is_over(task: dict) -> bool:
    minutes = task.get("minutes")
    return bool(minutes) and used_seconds(task) >= minutes * 60
