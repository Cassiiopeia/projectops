"""Seats of a self-hosted model: workers at once, on this computer and per lead; a seat is a lock record per task
Limits belong to the model: the lowest one any profile of it names holds, so a per-project setting can only lower them
reserved (dispatch) > claimed (claim) > gone once the ledger no longer holds the task, or never claimed in time
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Optional

from . import computer_locks, config, ledger, server_slots, store, unlimited
from .leases import has_passed, lease_end_text, now_text
from .refusal import Refusal
from .statuses import CLAIMABLE_STATUSES, HELD_STATUSES

SEAT_PREFIX = "model:"
# Limit keys of an unlimited profile > what the count covers (one row per limit: add a row for another scope)
TOTAL_KEY = "max_sessions"
PER_LEAD_KEY = "max_sessions_per_lead"
LIMIT_SCOPES = {TOTAL_KEY: "computer", PER_LEAD_KEY: "lead"}
# A dispatched worker that has not claimed within this time loses its seat (claim takes one again, or is refused)
RESERVE_MINUTES = ledger.UNSTARTED_MINUTES
_UNSAFE_CHARACTERS = re.compile(r"[^a-z0-9._-]+")
_NAME_LIMIT = 56  # lock name limit is 64, room for the slot number
# A seat taken for a worker another computer sent: no run here holds it, the lease frees a forgotten one
EXTERNAL_PREFIX = "external-"
EXTERNAL_LEASE_MINUTES = 12 * 60


@dataclass(frozen=True)
class Seat:
    """What a capped model needs: lock name of its seats and both limits (None: that limit is off)"""
    name: str
    alias: str
    total: Optional[int]
    per_lead: Optional[int]


def declared(effective) -> list:
    """The computer's own profiles (config.json without the per-project layers), then those in force for this project"""
    own = unlimited.parsed(config.user_settings().get(unlimited.UNLIMITED_KEY))[0]
    return [*own, *unlimited.configured(effective)[0]]


def seat_of(effective, profile: unlimited.UnlimitedProfile, machine: Optional[str] = None) -> Optional[Seat]:
    """None for a model without a limit; machine: the model is served there, counted on this computer"""
    # Compared the way the seat is named, so another spelling of the id cannot name the same seat with a higher limit
    same_model = [profile, *(other for other in declared(effective) if _slug(other.model) == _slug(profile.model))]
    total, per_lead = (min((getattr(other, key) for other in same_model if getattr(other, key) is not None), default=None)
                       for key in unlimited.LIMIT_KEYS)
    if total is None and per_lead is None:
        return None
    # Keyed by the model id, so two aliases of one served model share the seats
    parts = [machine, profile.model] if machine else [profile.model]
    slug = ":".join(_slug(part) for part in parts)
    return Seat((SEAT_PREFIX + slug)[:_NAME_LIMIT], profile.alias, total, per_lead)


def _slug(text: str) -> str:
    return _UNSAFE_CHARACTERS.sub("-", text.lower()).strip("-") or "x"


def seats_configured(effective) -> list:
    """One Seat per capped model in the config"""
    found: dict = {}
    for profile in declared(effective):
        seat = seat_of(effective, profile)
        if seat:
            found.setdefault(seat.name, seat)
    return list(found.values())


def of_machine_worker(effective, machine_name: str, agent: str, model: str) -> Optional[Seat]:
    """The seat of the model a worker on another computer uses, when a capped profile declares that model"""
    wanted = {model, f"{agent}/{model}", f"{agent}:{model}"}
    for profile in declared(effective):
        if profile.model in wanted or profile.qualified_model in wanted:
            return seat_of(effective, profile, machine_name)
    return None


def slots_for(effective, name: str) -> int:
    """How many holders `lock take <name>` allows: the computer limit of that model, else one"""
    for seat in seats_configured(effective):
        if seat.name == name:
            return seat.total or computer_locks.MAX_SLOTS
    return 1


def reserve(context, seat: Seat, task_id: str, agent_id: Optional[str] = None, is_claim: bool = False):
    """A seat for this task: already held > renewed; free > taken; else Refusal model_seats_full
    Holders that can never come back are dropped first, so a dead worker does not block the model
    """
    record = _take(context, seat, task_id, agent_id, is_claim)
    if isinstance(record, Refusal) and _drop_dead_holders(seat.name):
        record = _take(context, seat, task_id, agent_id, is_claim)
    return record


def has_room(context, seat: Seat) -> bool:
    """A dispatch now would get a seat"""
    computer_locks.held()  # drops seats that are over
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
    # A seat this run got with `lock wait` and has not used yet is room too
    is_waited_for = any(computer_locks.is_slot_of(key, seat.name) and record["run_id"] == context.run_id
                        and not record.get("task_id") for key, record in data["locks"].items())
    return is_waited_for or _full_refusal(data, seat, context.run_id, "") is None


def mark_claimed(context, task_id: str, agent_id: str) -> bool:
    """The task's seat passes to the claiming worker; False when the task has none"""
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        record = _find(data["locks"], context.run_id, task_id)
        if record is None:
            return False
        record.update(agent_id=agent_id, is_claimed=True)
        store.write_json(computer_locks.locks_path(), data)
    return True


def release_pending(run_id: str, task_id: str) -> None:
    """Gives back a seat reserved for a worker that was never claimed (refused dispatch, new dispatch)"""
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        keys = [key for key, record in data["locks"].items() if record.get("task_id") == task_id
                and record["run_id"] == run_id and not record.get("is_claimed")]
        if keys:
            for key in keys:
                del data["locks"][key]
            store.write_json(computer_locks.locks_path(), data)


def refresh(record: dict) -> Optional[dict]:
    """A seat record as it stands now, by the ledger of its run; None when it is over"""
    task = ledger.get_task(store.run_dir(record["project"], record["run_id"]), record["task_id"])
    if isinstance(task, Refusal):
        return None
    if task["status"] in HELD_STATUSES:
        # Held without the mark yet: the claim is just being written down (mark_claimed follows it)
        if record.get("is_claimed") and task.get("agent_id") != record["agent_id"]:
            return None
        record["lease_until"] = task.get("lease_until") or record["lease_until"]
        return record
    is_waiting_for_claim = (not record.get("is_claimed") and task["status"] in CLAIMABLE_STATUSES
                            and time.time() - record["reserved_at"] <= RESERVE_MINUTES * 60)
    return record if is_waiting_for_claim else None


def rows(effective) -> list:
    """Each capped model with its limits and who holds its seats now (lock list and status show the same)"""
    held = computer_locks.held()
    return [{"name": seat.name, "alias": seat.alias, TOTAL_KEY: seat.total, PER_LEAD_KEY: seat.per_lead,
             "holders": [_holder_text(row) for row in held if computer_locks.is_slot_of(row["name"], seat.name)]}
            for seat in seats_configured(effective)]


def lines(texts, seat_rows: list) -> list:
    """One summary line per capped model (status and setup word it alike)"""
    return [texts.text("status.model_seats", alias=row["alias"], name=row["name"], count=len(row["holders"]),
                       total=row[TOTAL_KEY] or "-", per_lead=row[PER_LEAD_KEY] or "-",
                       holders=", ".join(row["holders"]) or "-") for row in seat_rows]


def over_server_slots(texts, effective) -> list:
    """A warning for each model whose computer limit is higher than the slots its server reports"""
    warnings = []
    for profile in declared(effective):
        seat = seat_of(effective, profile)
        if not profile.slots_url or seat is None or seat.total is None:
            continue
        slots = server_slots.reported(profile.slots_url)
        if slots is not None and seat.total > slots:
            warning = texts.text("status.model_seats_over_slots", alias=profile.alias, total=seat.total, slots=slots)
            if warning not in warnings:
                warnings.append(warning)
    return warnings


def _holder_text(record: dict) -> str:
    run = record.get("run_name") or record["run_id"]
    minutes = int((time.time() - record["held_from"]) / 60)
    return f"{run} {record.get('task_id') or '-'} ({record['agent_id']}, {minutes}m)"


def _find(locks: dict, run_id: str, task_id: str) -> Optional[dict]:
    return next((record for record in locks.values()
                 if record["run_id"] == run_id and record.get("task_id") == task_id), None)


def _take(context, seat: Seat, task_id: str, agent_id: Optional[str], is_claim: bool):
    """Counted and written under one lock, so two leads cannot both get the last seat"""
    run_meta = store.read_json(context.run / store.RUN_FILE_NAME, {})
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        locks = data["locks"]
        record = _find(locks, context.run_id, task_id)
        if record is None:
            # A seat this run got with `lock wait` and not yet used for a task
            record = next((item for key, item in sorted(locks.items()) if computer_locks.is_slot_of(key, seat.name)
                           and item["run_id"] == context.run_id and not item.get("task_id")), None)
            if record is None:
                refusal = _full_refusal(data, seat, context.run_id, task_id)
                if refusal:
                    return refusal
                record = _new_record(data, seat, context.run_id, context.project_info.key, run_meta.get("name"))
        record.update(task_id=task_id, agent_id=agent_id or f"reserved:{task_id}", is_claimed=is_claim,
                      reserved_at=time.time(), lease_until=lease_end_text(RESERVE_MINUTES), is_kept=True)
        store.write_json(computer_locks.locks_path(), data)
    return record


def _full_refusal(data: dict, seat: Seat, run_id: str, task_id: str) -> Optional[Refusal]:
    taken = {key: record for key, record in data["locks"].items() if computer_locks.is_slot_of(key, seat.name)}
    own_count = sum(1 for record in taken.values() if record["run_id"] == run_id)
    # A waiter of another run is served first
    queue = [entry for entry in data.get("queues", {}).get(seat.name, [])
             if time.time() - entry["seen_at"] <= computer_locks.WAITER_FRESH_SECONDS]
    if seat.per_lead is not None and own_count >= seat.per_lead:
        limit_key, limit = PER_LEAD_KEY, seat.per_lead
    elif seat.total is not None and len(taken) >= seat.total:
        limit_key, limit = TOTAL_KEY, seat.total
    elif queue and queue[0]["run_id"] != run_id:
        limit_key, limit = TOTAL_KEY, seat.total
    else:
        return None
    holders = [_holder_text(record) for _, record in sorted(taken.items())]
    return Refusal("model_seats_full", {"task_id": task_id, "name": seat.name, "alias": seat.alias, "limit_key": limit_key,
                                        "limit": limit, "scope": LIMIT_SCOPES[limit_key], "holders": holders,
                                        "count": len(holders)})


def _new_record(data: dict, seat: Seat, run_id: str, project: str, run_name: Optional[str]) -> dict:
    keys = (seat.name, *(f"{seat.name}/{number}" for number in range(2, computer_locks.MAX_SLOTS + 1)))
    key = next(key for key in keys if key not in data["locks"])
    data["last_grant"] += 1
    data["locks"][key] = record = {
        "run_id": run_id, "project": project, "run_name": run_name, "runtime": None,
        "session_ids": [], "since": now_text(), "seen_at": time.time(), "used_at": time.time(), "expected_minutes": None,
        "held_from": time.time(), "grant": data["last_grant"], "waiting": [], "minutes": RESERVE_MINUTES, "told": [],
        "runner": None}
    return record


def take_external(seat: Seat, holder: str):
    """A seat of this computer for a worker sent from another one > its record, or Refusal model_seats_full"""
    computer_locks.held()  # drops seats that are over
    _drop_dead_holders(seat.name)
    run_id = EXTERNAL_PREFIX + _UNSAFE_CHARACTERS.sub("-", holder.lower())  # a plain folder name: readers look for its run
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        record = _find(data["locks"], run_id, holder)
        if record is None:
            refusal = _full_refusal(data, seat, run_id, holder)
            if refusal:
                return refusal
            record = _new_record(data, seat, run_id, "-", "another computer")
        record.update(task_id=holder, agent_id=run_id, is_claimed=False, is_external=True, reserved_at=time.time(),
                      lease_until=lease_end_text(EXTERNAL_LEASE_MINUTES), is_kept=True)
        store.write_json(computer_locks.locks_path(), data)
    return record


def give_external(holder: str) -> int:
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        keys = [key for key, record in data["locks"].items() if record.get("is_external") and record.get("task_id") == holder]
        for key in keys:
            del data["locks"][key]
        if keys:
            store.write_json(computer_locks.locks_path(), data)
    return len(keys)


def _drop_dead_holders(name: str) -> bool:
    """Seats whose worker the app ended, or whose lease passed with the worker judged dead; True when one was dropped"""
    from . import app_state, lock_holders  # they import the modules that use this one

    dead = []
    for record in computer_locks.held():
        if not computer_locks.is_slot_of(record["name"], name) or not record.get("is_claimed"):
            continue
        run = store.run_dir(record["project"], record["run_id"])
        is_gone = bool(app_state.ended_ids(run, [record["agent_id"]])) or (
            has_passed(record["lease_until"]) and lock_holders.verdict(run, record["agent_id"])[0] == lock_holders.DEAD)
        if is_gone:
            dead.append(record["grant"])
    if not dead:
        return False
    with store.locked(computer_locks.locks_path()):
        data = computer_locks.read_locks()
        data["locks"] = {key: record for key, record in data["locks"].items() if record["grant"] not in dead}
        store.write_json(computer_locks.locks_path(), data)
    return True
