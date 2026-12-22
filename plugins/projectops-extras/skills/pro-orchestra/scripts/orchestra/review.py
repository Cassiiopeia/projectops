"""Lead decisions on a held or reported task: return with points, approve a design, give more minutes, split it
Each writes the ledger first; the message to the worker is made afterwards and can be asked for again
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from typing import Optional, Union

from . import ledger, points, task_clock
from .defaults import REVIEW_KINDS
from .leases import lease_end_text, now_text
from .refusal import Refusal
from .scopes import is_valid_scope

RETURNABLE_STATUSES = (ledger.STATUS_REPORTED, ledger.STATUS_DESIGNED, ledger.STATUS_VERIFIED)
# Statuses of a dependant that has not used the work yet; a verified task goes back only while every dependant is in one
UNSTARTED_STATUSES = (ledger.STATUS_TODO, ledger.STATUS_CANCELLED)
SPLITTABLE_STATUSES = (ledger.STATUS_TODO, ledger.STATUS_CLAIMED, ledger.STATUS_RUNNING, ledger.STATUS_DESIGNED,
                       ledger.STATUS_REPORTED, ledger.STATUS_FAILED, ledger.STATUS_INTERRUPTED)
DESIGN_MAX_LINES = 20
MAX_EXTEND_MINUTES = 100000


def key_of(*parts: str) -> str:
    """The same command with the same file is the same order, not a new one"""
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:16]


def is_repeat(task: dict, key: str) -> bool:
    return (task.get("sent") or {}).get("key") == key and task["status"] in (ledger.STATUS_RUNNING, ledger.STATUS_SPLIT)


def hand_in_design(run: Path, task_id: str, text: str, agent_id: Optional[str], answers: Optional[str]) -> Union[dict, Refusal]:
    """active > designed; the worker waits for approve or return"""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not lines or len(lines) > DESIGN_MAX_LINES:
        return Refusal("bad_design", {"max_lines": DESIGN_MAX_LINES, "lines": len(lines)})

    def hand_in(task: dict, tasks: list) -> Optional[Refusal]:
        if task["status"] not in ledger.ACTIVE_STATUSES:
            return Refusal("not_active", {"task_id": task_id, "status": task["status"]})
        if agent_id is not None and agent_id != task["agent_id"]:
            return Refusal("not_owner", {"task_id": task_id, "owner_agent_id": task["agent_id"], "caller_agent_id": agent_id})
        refusal = points.answer(task, answers)
        if refusal:
            return refusal
        task_clock.stop(task)
        returns = (task.get("design") or {}).get("returns", 0)
        task.update({"status": ledger.STATUS_DESIGNED, "lease_until": None,
                     "design": {"lines": lines, "approved_at": None, "returns": returns}})
        return None

    return ledger.change_task(run, task_id, hand_in)


def return_task(run: Path, task_id: str, text: str, max_rounds: int, lease_minutes: float) -> Union[dict, Refusal]:
    """reported, designed or verified > running with a new round of points; refused at the round cap, and for a verified
    task once a dependant other than a review has started"""
    parsed = points.parse(text)
    if isinstance(parsed, Refusal):
        return parsed
    key = key_of("return", task_id, text)

    def send_back(task: dict, tasks: list) -> Optional[Refusal]:
        if is_repeat(task, key):
            return None
        if task["status"] not in RETURNABLE_STATUSES:
            return Refusal("not_returnable", {"task_id": task_id, "status": task["status"]})
        if task.get("commit"):
            return Refusal("return_unsupported", {"task_id": task_id})
        if task.get("rounds", 0) >= max_rounds:
            return Refusal("stop_and_decide", {"task_id": task_id, "rounds": task["rounds"]})
        if task["status"] == ledger.STATUS_VERIFIED:
            started = _started_dependants(task_id, tasks)
            if started:
                return Refusal("dependants_started", {"task_id": task_id, "dependants": started})
            task.pop("proof", None)
        if task["status"] == ledger.STATUS_DESIGNED:
            task["design"]["returns"] += 1
        points.add(task, parsed)
        _go_on(task, lease_minutes, key)
        return None

    return ledger.change_task(run, task_id, send_back)


def _started_dependants(task_id: str, tasks: list) -> list:
    """Tasks other than reviews that depend on this one and have already started (their work may build on it)"""
    return [task["id"] for task in tasks if task_id in (task.get("depends_on") or [])
            and task.get("kind") not in REVIEW_KINDS and task["status"] not in UNSTARTED_STATUSES]


def approve(run: Path, task_id: str, lease_minutes: float) -> Union[dict, Refusal]:
    """designed > running: the code may start"""
    key = key_of("approve", task_id)

    def accept(task: dict, tasks: list) -> Optional[Refusal]:
        if is_repeat(task, key):
            return None
        if task["status"] != ledger.STATUS_DESIGNED:
            return Refusal("not_designed", {"task_id": task_id, "status": task["status"]})
        task["design"]["approved_at"] = now_text()
        _go_on(task, lease_minutes, key)
        return None

    return ledger.change_task(run, task_id, accept)


def extend(run: Path, task_id: str, minutes: float) -> Union[dict, Refusal]:
    """The lead chose to go on: the next warning comes at the new limit"""
    if not 0 < minutes <= MAX_EXTEND_MINUTES:
        return Refusal("bad_minutes")

    def give(task: dict, tasks: list) -> Optional[Refusal]:
        if not task.get("minutes"):
            return Refusal("no_time_limit", {"task_id": task_id})
        used = task_clock.used_seconds(task) / 60
        task["minutes"] = round(max(task["minutes"], used) + minutes, 1)
        task.setdefault("extensions", []).append({"time": now_text(), "minutes": minutes})
        task.pop("over_limit_at", None)
        return None

    return ledger.change_task(run, task_id, give)


def parse_parts(text: str) -> Union[list, Refusal]:
    """Lines 'title | scope, scope', two or more"""
    parts = []
    for line in (entry for entry in text.splitlines() if entry.strip()):
        title, _, scope_text = line.partition("|")
        scope = [entry.strip() for entry in scope_text.split(",") if entry.strip()]
        if not title.strip() or not scope or not is_valid_scope(scope):
            return Refusal("bad_split", {"line": line.strip()})
        parts.append((title.strip(), scope))
    return parts if len(parts) > 1 else Refusal("bad_split", {"line": text.strip()})


def split(run: Path, task_id: str, text: str) -> Union[dict, Refusal]:
    """The task ends as split, its parts are added; returns {task, parts, was_held}"""
    parsed = parse_parts(text)
    if isinstance(parsed, Refusal):
        return parsed
    key = key_of("split", task_id, text)

    def cut(tasks: list) -> Union[dict, Refusal]:
        task = next((candidate for candidate in tasks if candidate.get("id") == task_id), None)
        if task is None:
            return Refusal("unknown_task", {"task_id": task_id})
        if not is_repeat(task, key):
            refusal = ledger.run_closed_refusal(run)
            if refusal:
                return refusal
            if task["status"] not in SPLITTABLE_STATUSES:
                return Refusal("not_splittable", {"task_id": task_id, "status": task["status"]})
            was_held = task["status"] in ledger.HELD_STATUSES
            parts = []
            for title, scope in parsed:
                parts.append(_part_of(task, ledger.next_task_id(tasks), title, scope, tasks))
            task_clock.stop(task)
            task.update({"status": ledger.STATUS_SPLIT, "lease_until": None, "split_into": parts,
                         "sent": {"key": key, "was_held": was_held}})
        return {"task": copy.deepcopy(task), "was_held": task["sent"]["was_held"],
                "parts": [copy.deepcopy(candidate) for candidate in tasks if candidate["id"] in task["split_into"]]}

    return ledger.change_tasks(run, cut)


def record_call(run: Path, task_id: str, call: dict) -> None:
    """Kept so that running the same command again gives the same call and counts no message"""
    def keep(task: dict, tasks: list) -> None:
        task["sent"]["call"] = call

    ledger.change_task(run, task_id, keep)


def _go_on(task: dict, lease_minutes: float, key: str) -> None:
    task_clock.start(task, lease_minutes)
    task.update({"status": ledger.STATUS_RUNNING, "lease_until": lease_end_text(lease_minutes), "sent": {"key": key}})


def _part_of(parent: dict, part_id: str, title: str, scope: list, tasks: list) -> str:
    """A new todo task that inherits kind, dependencies, place of work and an approved design"""
    part = ledger.new_task(part_id, title, parent["kind"], scope, list(parent["depends_on"]))
    part.update({key: parent[key] for key in ledger.WORK_KEYS if parent.get(key)})
    part["split_from"] = parent["id"]
    if part.get("order"):
        part["order"] = f"Do only your part: {title}\nThe order of the whole task, for context:\n{parent['order']}"
    if (parent.get("design") or {}).get("approved_at"):
        part["design"] = copy.deepcopy(parent["design"])
    tasks.append(part)
    return part_id
