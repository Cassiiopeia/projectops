"""The take-over package: at most one screen a new lead reads first, made by code from the run's files
Order: what waits for the user, what each worker does, what was promised, unhandled messages, the next three steps
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import decisions, inbox, ledger, notes, presence, roster, store
from .brief import one_line
from .leases import parse_timestamp

PACKAGE_MAX_LINES = 40
# Lines each section may show before the rest is left to its file
SECTION_LIMITS = {"waits": 8, "workers": 8, "promised": 7, "messages": 4}
NEXT_STEPS_SHOWN = 3
VALUE_MAX_CHARACTERS = 120
STATE_TEXTS = {presence.ENDED: " ENDED WITHOUT A REPORT", presence.UNKNOWN: " (state unknown)"}
MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 24 * MINUTES_PER_HOUR


def render(run: Path, worker_states: Optional[dict] = None) -> str:
    run = Path(run)
    tasks = ledger.list_tasks(run)
    all_notes = notes.all_notes(run)
    goal = store.read_json(run / store.RUN_FILE_NAME, {}).get("goal")
    lines = [f"Run {run.name}: {one_line(goal, VALUE_MAX_CHARACTERS) if goal else 'no goal set'}"]
    lines += _section("Waits for the user", _waiting_lines(run, all_notes), SECTION_LIMITS["waits"], run / "decisions.md")
    lines += _section("Workers", _worker_lines(run, tasks, worker_states or {}), SECTION_LIMITS["workers"], run / store.LEDGER_FILE_NAME)
    lines += _section("Promised, decided, watch out", _note_lines(all_notes), SECTION_LIMITS["promised"], notes.path_of(run))
    lines += _section("Messages nobody handled", _message_lines(run), SECTION_LIMITS["messages"], inbox.path_of(run))
    lines += ["Next:"] + (_next_steps(run, tasks) or ["- nothing is pending in the ledger"])
    lines.append(f"Details: {run}")
    return "\n".join(lines[:PACKAGE_MAX_LINES])


def age_of(time_text) -> str:
    """'5m ago', '3h ago', '2d ago'; 'age unknown' for an unreadable time"""
    moment = parse_timestamp(time_text)
    if moment is None:
        return "age unknown"
    minutes = max(0, int((datetime.now(timezone.utc) - moment).total_seconds() // 60))
    if minutes >= MINUTES_PER_DAY:
        return f"{minutes // MINUTES_PER_DAY}d ago"
    return f"{minutes // MINUTES_PER_HOUR}h ago" if minutes >= MINUTES_PER_HOUR else f"{minutes}m ago"


def _section(title: str, items: list, limit: int, source: Path) -> list:
    if not items:
        return [f"{title}: nothing"]
    rest = [f"- {len(items) - limit} more in {source.name}"] if len(items) > limit else []
    return [f"{title}:", *items[:limit], *rest]


def _waiting_lines(run: Path, all_notes: list) -> list:
    asked = [f"- {decision['id']}: {one_line(decision.get('question'), VALUE_MAX_CHARACTERS)} "
             f"({age_of(decision.get('created_at'))})" for decision in decisions.list_open_decisions(run)]
    return asked + _note_rows(note for note in all_notes if note.get("kind") == notes.KIND_WAITING)


def _note_lines(all_notes: list) -> list:
    """Newest first"""
    return _note_rows(note for note in reversed(all_notes) if note.get("kind") != notes.KIND_WAITING)


def _note_rows(rows) -> list:
    return [f"- [{note.get('kind')}] {one_line(note.get('text'), VALUE_MAX_CHARACTERS)}{notes.link_text(note)} ({age_of(note.get('time'))})"
            for note in rows]


def _worker_lines(run: Path, tasks: list, worker_states: dict) -> list:
    lines = []
    for task in tasks:
        if task.get("status") not in ledger.HELD_STATUSES:
            continue
        entry = roster.agent_by_id(run, task.get("agent_id")) if task.get("agent_id") else None
        runtime = (entry.runtime if entry else None) or task.get("runtime") or "?"
        reach = (entry.runtime_ref if entry else None) or task.get("agent_id") or "?"
        started = (task.get("metrics") or {}).get("started") or task.get("dispatched_at")
        lines.append(f"- {task['id']} [{task.get('status')}] {one_line(task.get('title'), VALUE_MAX_CHARACTERS)}: "
                     f"{runtime} {reach} (started {age_of(started)}){STATE_TEXTS.get(worker_states.get(task['id']), '')}")
    return lines


def _message_lines(run: Path) -> list:
    return [f"- {entry['id']} {entry.get('from')} {entry.get('kind')} {entry.get('task') or ''}: "
            f"{one_line(entry.get('text'), VALUE_MAX_CHARACTERS)} ({age_of(entry.get('time'))})"
            for entry in inbox.unhandled(run)]


def _next_steps(run: Path, tasks: list) -> list:
    """Judge what was reported, decide on what failed or stopped, then start what is ready"""
    steps = [f"- verify or fail {task['id']} (reported)" for task in tasks if task.get("status") == ledger.STATUS_REPORTED]
    steps += [f"- approve or return {task['id']} (design waits)" for task in tasks if task.get("status") == ledger.STATUS_DESIGNED]
    steps += [f"- retry or drop {task['id']} ({task.get('status')})" for task in tasks
              if task.get("status") in (ledger.STATUS_FAILED, ledger.STATUS_INTERRUPTED)]
    steps += [f"- dispatch {task['id']} (ready)" for task in ledger.ready_tasks(run)]
    return steps[:NEXT_STEPS_SHOWN]
