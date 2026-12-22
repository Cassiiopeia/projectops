"""Figures of one run from its metrics events: tasks grouped by kind, runtime and profile, and the run's own counters
Pure functions over the event list (dicts as logged); nothing is read or written here
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from . import orphans

EVENT_CLAIM = "claim"
EVENT_REPORT = "report"
EVENT_VERIFY = "verify"
EVENT_FAIL = "fail"
EVENT_INTERRUPTED = "interrupted"
EVENT_HANDOFF = "handoff"
EVENT_REFRESH = "refresh"
EVENT_RESUME = "resume"
EVENT_REAPED = "reaped"
EVENT_DECISION_ASKED = "decision_asked"
EVENT_CLOSE = "close"
# Events about one task's work (the others belong to the run)
TASK_EVENTS = (EVENT_CLAIM, EVENT_REPORT, EVENT_VERIFY, EVENT_FAIL, EVENT_INTERRUPTED)
# Digits kept after the point in wall minutes
MINUTES_DECIMALS = 1
SECONDS_PER_MINUTE = 60


def summarize(events: list) -> dict:
    """{event_count, tasks, groups, totals}: groups hold count, wall minutes, attempts and interruptions per kind/runtime/profile
    tasks counts the claimed tasks (metrics.summary replaces it with the ledger's count); wall time runs from a task's first claim to its verify, else to its last report
    """
    task_rows = task_rows_of(events)
    groups = _groups(task_rows)
    return {"event_count": len(events), "tasks": len(task_rows), "groups": groups, "totals": _totals(task_rows, groups, events)}


# Tasks

def task_rows_of(events: list) -> list:
    """One row per task that has task events: id, where it ran last, the agents that claimed it (first claim first), claims,
    interruptions, first claim, verify or last report
    """
    rows: dict = {}
    for event in events:
        task_id = event.get("task")
        if event.get("event") not in TASK_EVENTS or not isinstance(task_id, str):
            continue
        row = rows.setdefault(task_id, {"task": task_id, "kind": None, "runtime": None, "profile": None, "agents": [],
                                        "claims": 0, "interruptions": 0, "first_claim_at": None, "verified_at": None,
                                        "last_report_at": None})
        # The latest event names where the task ran last (a retry may have moved it to another model)
        for field in ("kind", "runtime", "profile"):
            row[field] = event.get(field) or row[field]
        moment = _time_of(event)
        if event["event"] == EVENT_CLAIM:
            row["claims"] += 1
            if isinstance(event.get("agent"), str) and event["agent"] not in row["agents"]:
                row["agents"].append(event["agent"])
            row["first_claim_at"] = _earlier(row["first_claim_at"], moment)
        elif event["event"] == EVENT_INTERRUPTED:
            row["interruptions"] += 1
        elif event["event"] == EVENT_VERIFY:
            row["verified_at"] = _later(row["verified_at"], moment)
        elif event["event"] == EVENT_REPORT:
            row["last_report_at"] = _later(row["last_report_at"], moment)
    return list(rows.values())


def _wall_minutes(row: dict) -> Optional[float]:
    end = row["verified_at"] or row["last_report_at"]
    if row["first_claim_at"] is None or end is None or end < row["first_claim_at"]:
        return None
    return (end - row["first_claim_at"]).total_seconds() / SECONDS_PER_MINUTE


def _groups(task_rows: list) -> list:
    """One group per kind/runtime/profile (sorted by those names): task count, wall minutes, claims as attempts, interruptions"""
    grouped: dict = {}
    for row in task_rows:
        group = grouped.setdefault((row["kind"], row["runtime"], row["profile"]),
                                   {"count": 0, "wall_minutes": 0.0, "attempts": 0, "interruptions": 0})
        group["count"] += 1
        # Failed or abandoned tasks (no verify and no report event) add 0 wall minutes
        group["wall_minutes"] += _wall_minutes(row) or 0.0
        group["attempts"] += row["claims"]
        group["interruptions"] += row["interruptions"]
    groups = [{"kind": kind, "runtime": runtime, "profile": profile, **figures,
               "wall_minutes": round(figures["wall_minutes"], MINUTES_DECIMALS)}
              for (kind, runtime, profile), figures in grouped.items()]
    return sorted(groups, key=lambda group: (group["kind"] or "", group["runtime"] or "", group["profile"] or ""))


# Run

def _totals(task_rows: list, groups: list, events: list) -> dict:
    return {"verified_tasks": sum(1 for row in task_rows if row["verified_at"] is not None),
            "wall_minutes": round(sum(group["wall_minutes"] for group in groups), MINUTES_DECIMALS),
            "attempts": sum(group["attempts"] for group in groups),
            "interruptions": sum(group["interruptions"] for group in groups),
            "handoffs": _count_of(events, EVENT_HANDOFF), "refreshes": _count_of(events, EVENT_REFRESH),
            "resumes": _count_of(events, EVENT_RESUME), "decisions_asked": _count_of(events, EVENT_DECISION_ASKED),
            "orphans_reaped": sum(_orphans_settled_by(event) for event in events if event.get("event") == EVENT_REAPED)}


def _count_of(events: list, event_name: str) -> int:
    return sum(1 for event in events if event.get("event") == event_name)


def _orphans_settled_by(reaped_event: dict) -> int:
    """Orphans a reap pass adopted, told to stop or ended with their parent (from the event's counts)"""
    counts = reaped_event.get("counts")
    counts = counts if isinstance(counts, dict) else {}
    return sum(_whole_number(counts.get(action)) for action in orphans.SETTLING_ACTIONS)


def _whole_number(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


# Times

def _time_of(event: dict) -> Optional[datetime]:
    """The event's time; a time without a zone counts as UTC; None when missing or unreadable"""
    try:
        moment = datetime.fromisoformat(event["time"])
    except (KeyError, TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _earlier(first: Optional[datetime], second: Optional[datetime]) -> Optional[datetime]:
    return second if first is None else first if second is None else min(first, second)


def _later(first: Optional[datetime], second: Optional[datetime]) -> Optional[datetime]:
    return second if first is None else first if second is None else max(first, second)
