"""Things that exist once on this computer (a phone, a signed-in browser, a release): one holder, shared by every run
work/orchestra/locks.json. A lock of a closed or removed run is free; one past its lease is stale and passes on only
after the holder's agent was seen gone or idle. Every new grant has a higher number
"""
from __future__ import annotations

import difflib
import re
import time
from dataclasses import dataclass
from typing import Optional

from . import store
from . import agent_ids, model_seats
from .device_lock_bridge import normalise_lock_name as _lowercased
from . import proc
from .leases import has_passed, lease_end_text, now_text, parse_timestamp
from .projectops_paths import work_dir
from .refusal import Refusal

FILE_NAME = "locks.json"
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9:._/-]{0,63}")
# What the caller may report about the holder of a stale lock
HOLDER_STATES = ("gone", "idle")
# A waiter in the queue counts while its lock wait has looked within this many seconds
WAITER_FRESH_SECONDS = 60
# One of the waiters asks the app whether the holder was closed, at most once per this many seconds
ENDED_LOOK_SECONDS = 30
# A closed but resumable holder keeps its lock until it was seen closed again this long after (rides out an app restart)
CLOSED_CONFIRM_SECONDS = 60
# How long a "left the queue" mark is kept for a wait that is still running
LEFT_MARK_SECONDS = 86400
# The one lock with several slots (heavy work: builds, tests, video analysis); `heavy` is the short name for it
HEAVY_NAME = "heavy-build"
HEAVY_ALIAS = "heavy"
# Most slots one lock name can have (a model without a computer limit still counts its holders)
MAX_SLOTS = 16
# How alike two lock names must be for a new one to be called a likely typo (difflib ratio)
SIMILAR_NAME_RATIO = 0.85
# A holder is looked at once per this many seconds; seconds with no build before it counts as not working
IDLE_LOOK_SECONDS = 60
IDLE_HOLDER_SECONDS = 600


@dataclass(frozen=True)
class Holder:
    run_id: str
    project: str
    run_name: Optional[str]
    agent_id: str
    runtime: Optional[str]
    # Ids the holder's environment gives (pro-launch matches its own session against them)
    session_ids: tuple = ()


def normalise_lock_name(name: str) -> str:
    """Lowercase, and the short name of the heavy lock written out"""
    lowered = _lowercased(name)
    return HEAVY_NAME if lowered == HEAVY_ALIAS else lowered


def take(name: str, holder: Holder, minutes: float, holder_observed: Optional[str] = None,
         dead_grant: Optional[int] = None, is_stopped=None, is_waiting: bool = False, is_kept: bool = False,
         rank=None, expected_minutes: Optional[float] = None, slots: int = 1, wait_started: Optional[float] = None):
    """Free, or already this agent's (renewed, same grant) > the record. Else lock_held, or lock_stale until the holder is checked
    dead_grant: the grant whose holder was checked and can never give it back (passes on, lease ended or not)
    is_waiting: a lock wait; it queues, and a free lock goes to the first waiter still looking (is_stopped skips waiters)
    rank: queue entry > number, the lowest is served first (task priority); equal ones keep their order of arrival
    expected_minutes: how long the holder says it needs; over it, the lead is told once
    is_kept: an explicit take or wait; such a lock stays after a `lock run` under it ends
    slots: how many may hold it at once (name, name/2, ...); they share one queue
    wait_started: when this lock wait began; a `lock leave` made after it ends the wait (lock_left)
    A refused caller is recorded as waiting. Names are lowercased first (galaxy-R39M207PJ0T = galaxy-r39m207pj0t)
    """
    name = normalise_lock_name(name)
    if not NAME_PATTERN.fullmatch(name):
        return Refusal("bad_lock_name", {"name": name[:64]})
    with store.locked(locks_path()):
        data = read_locks()
        key = _slot_for(data["locks"], name, holder, slots, dead_grant)
        record = data["locks"].get(key)
        is_own = record is not None and (record["run_id"], record["agent_id"]) == (holder.run_id, holder.agent_id)
        is_stale = record is not None and has_passed(record["lease_until"])
        is_dead = record is not None and record["grant"] == dead_grant
        queue = data.setdefault("queues", {}).setdefault(name, [])
        if is_waiting and not is_own and _has_left(data, name, holder, wait_started):
            return Refusal("lock_left", {"name": name})
        if is_waiting and not is_own:
            _look_in_queue(queue, holder)
        if record is not None and not is_own and not (is_dead or (is_stale and holder_observed in HOLDER_STATES)):
            _add_waiter(record, holder)
            store.write_json(locks_path(), data)
            return Refusal("lock_stale" if is_stale else "lock_held", {
                "name": name, "holder_run": record["run_name"] or record["run_id"], "holder_agent": record["agent_id"],
                "holder_runtime": record["runtime"], "since": record["since"], "lease_until": record["lease_until"]})
        first = None if is_own else _first_waiter(queue, is_stopped, rank)
        if first and (first["run_id"], first["agent_id"]) != (holder.run_id, holder.agent_id):
            store.write_json(locks_path(), data)
            return Refusal("lock_queued", {"name": name, "next_agent": first["agent_id"]})
        queue[:] = [entry for entry in queue if (entry["run_id"], entry["agent_id"]) != (holder.run_id, holder.agent_id)]
        waiting = [entry for entry in (record or {}).get("waiting", [])
                   if (entry["run_id"], entry["agent_id"]) != (holder.run_id, holder.agent_id)]
        if not is_own:
            data["last_grant"] += 1
            if record is not None and record.get("is_holder_resumable"):
                data.setdefault("lost", []).append({"run_id": record["run_id"], "agent_id": record["agent_id"], "name": key})
        granted = {"run_id": holder.run_id, "project": holder.project, "run_name": holder.run_name,
                   "agent_id": holder.agent_id, "runtime": holder.runtime, "session_ids": list(holder.session_ids),
                   "since": record["since"] if is_own else now_text(), "lease_until": lease_end_text(minutes),
                   "seen_at": time.time(), "used_at": time.time(),
                   "expected_minutes": expected_minutes or (record.get("expected_minutes") if is_own else None),
                   "held_from": record.get("held_from", time.time()) if is_own else time.time(),
                   "grant": record["grant"] if is_own else data["last_grant"], "waiting": waiting,
                   "minutes": minutes, "told": record.get("told", []) if is_own else [],
                   "is_kept": is_kept or (is_own and record.get("is_kept", True)),
                   # Process of the `lock run` using it now: one command at a time, even for the same agent
                   "runner": record.get("runner") if is_own else None}
        # A take or renewal by the holder is work: the new record carries no idle clock
        data["locks"][key] = granted
        store.write_json(locks_path(), data)
    return granted


def _slot_of_grant(name: str, grant: int) -> str:
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
    return next((key for key, record in data["locks"].items() if is_slot_of(key, name) and record["grant"] == grant), name)


def family(name: str) -> list:
    """The names held now that belong to this lock: itself and its numbered slots"""
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
    return [key for key in sorted(data["locks"]) if is_slot_of(key, name)]


def held_slot(name: str, run_id: str, agent_id: str) -> str:
    """The slot of this lock the agent holds; the name itself when it holds none"""
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
    return next((key for key, record in sorted(data["locks"].items())
                 if is_slot_of(key, name) and (record["run_id"], record["agent_id"]) == (run_id, agent_id)), name)


def is_slot_of(key: str, name: str) -> bool:
    """The name itself, or a numbered slot of the heavy lock or of a model seat (name/2 ...)"""
    return key == name or ((name == HEAVY_NAME or name.startswith(model_seats.SEAT_PREFIX)) and key.startswith(f"{name}/"))


def _slot_for(locks: dict, name: str, holder: Holder, slots: int, dead_grant: Optional[int]) -> str:
    """The caller's own slot, else a free one, else one whose holder can never give it back; all full: the first"""
    keys = [name, *[f"{name}/{number}" for number in range(2, slots + 1)]]
    own = next((key for key, record in locks.items() if is_slot_of(key, name)
                and (record["run_id"], record["agent_id"]) == (holder.run_id, holder.agent_id)), None)
    # Slots above the caller's count may exist (another run's higher setting): they count too
    is_room = sum(1 for key in locks if is_slot_of(key, name)) < slots
    free = next((key for key in keys if key not in locks), None) if is_room else None
    dead = next((key for key in keys if key in locks and locks[key]["grant"] == dead_grant), None)
    return own or free or dead or name


def queue_up(name: str, holder: Holder, wait_started: Optional[float] = None):
    """A `lock wait` refused before the lock was looked at (a pro-launch lease holds the device) keeps its place too
    > lock_left when the agent was taken out of the queue since this wait began
    """
    name = normalise_lock_name(name)
    if not NAME_PATTERN.fullmatch(name):
        return None
    with store.locked(locks_path()):
        data = read_locks()
        if _has_left(data, name, holder, wait_started):
            return Refusal("lock_left", {"name": name})
        _look_in_queue(data.setdefault("queues", {}).setdefault(name, []), holder)
        store.write_json(locks_path(), data)


def leave(name: str, run_id: str, agent_id: str, is_stopped=None, rank=None) -> dict:
    """Takes the agent out of the line of a lock; who holds it is not touched
    > {was_queued, next_waiter: the queue entry that is now first because this agent left, else None}
    """
    name = normalise_lock_name(name)
    leaver = (run_id, agent_id)
    with store.locked(locks_path()):
        data = read_locks()
        queue = data.setdefault("queues", {}).setdefault(name, [])
        first = _first_waiter(queue, is_stopped, rank)
        was_first = first is not None and (first["run_id"], first["agent_id"]) == leaver
        records = [record for key, record in data["locks"].items() if is_slot_of(key, name)]
        was_queued = False
        for entries in [queue, *(record["waiting"] for record in records)]:
            kept = [entry for entry in entries if (entry["run_id"], entry["agent_id"]) != leaver]
            was_queued = was_queued or len(kept) != len(entries)
            entries[:] = kept
        now = time.time()
        marks = {key: left_at for key, left_at in data.get("left", {}).items() if now - left_at < LEFT_MARK_SECONDS}
        marks[_left_key(name, run_id, agent_id)] = now
        data["left"] = marks
        next_waiter = _first_waiter(queue, is_stopped, rank) if was_first else None
        store.write_json(locks_path(), data)
    return {"was_queued": was_queued, "next_waiter": next_waiter}


def _left_key(name: str, run_id: str, agent_id: str) -> str:
    return "|".join((name, run_id, agent_id))


def _has_left(data: dict, name: str, holder: Holder, wait_started: Optional[float]) -> bool:
    left_at = data.get("left", {}).get(_left_key(name, holder.run_id, holder.agent_id))
    return wait_started is not None and left_at is not None and left_at >= wait_started


def queues(rank=None) -> dict:
    """{lock name: agent ids still waiting, first in line first}"""
    with store.locked(locks_path()):
        data = read_locks()
    now = time.time()
    waiting = {name: [entry["agent_id"] for entry in sorted(queue, key=rank or (lambda _entry: 0))
                      if now - entry["seen_at"] <= WAITER_FRESH_SECONDS]
               for name, queue in data.get("queues", {}).items()}
    return {name: agents for name, agents in sorted(waiting.items()) if agents}


def hand_over(name: str, holder: Holder, minutes: float):
    """The lead's explicit take-over: `holder` has it now, whoever held it > (the record it replaced, {} when free,
    and the holder as granted: its run is the one the agent is queued in, so its own `lock wait` sees the lock as its own)
    """
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is not None and record["run_id"] != holder.run_id:
            return Refusal("lock_not_yours", {"name": name, "holder_run": record["run_name"] or record["run_id"],
                                              "holder_agent": record["agent_id"]})
        queue = data.setdefault("queues", {}).setdefault(name, [])
        # A waiter keeps it only if its own take asks to (`lock wait` does, `lock run` gives it back when it ends)
        is_waiting = any(entry["agent_id"] == holder.agent_id for entry in queue)
        holder = _as_queued(queue, holder)
        data["last_grant"] += 1
        data["locks"][name] = {"run_id": holder.run_id, "project": holder.project, "run_name": holder.run_name,
                               "agent_id": holder.agent_id, "runtime": holder.runtime, "session_ids": [],
                               "since": now_text(), "lease_until": lease_end_text(minutes), "seen_at": time.time(),
                               "held_from": time.time(), "grant": data["last_grant"],
                               "waiting": (record or {}).get("waiting", []), "minutes": minutes, "told": [],
                               "is_kept": not is_waiting, "runner": None}
        queue[:] = [entry for entry in queue if (entry["run_id"], entry["agent_id"]) != (holder.run_id, holder.agent_id)]
        store.write_json(locks_path(), data)
    return record or {}, holder


def _as_queued(queue: list, holder: Holder) -> Holder:
    """The holder under the run it waits in; unchanged when it waits in the lead's run or does not wait at all"""
    now = time.time()
    places = [entry for entry in queue
              if entry["agent_id"] == holder.agent_id and now - entry["seen_at"] <= WAITER_FRESH_SECONDS]
    if not places or any(entry["run_id"] == holder.run_id for entry in places):
        return holder
    place = places[0]
    run_meta = store.read_json(store.run_dir(place["project"], place["run_id"]) / store.RUN_FILE_NAME, {})
    return Holder(place["run_id"], place["project"], run_meta.get("name"), holder.agent_id, holder.runtime)


def give_turn(name: str, run_id: str, agent_id: str):
    """The holder lets the next in line go and joins the queue behind those already in it > the freed record
    The place holds until it waits for the lock again; meanwhile it does not block the others
    """
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or (record["run_id"], record["agent_id"]) != (run_id, agent_id):
            return Refusal("lock_not_yours", {"name": name, "holder_run": (record or {}).get("run_name") or "-",
                                              "holder_agent": (record or {}).get("agent_id") or "-"})
        queue = data.setdefault("queues", {}).setdefault(name, [])
        queue[:] = [entry for entry in queue if (entry["run_id"], entry["agent_id"]) != (run_id, agent_id)]
        queue.append({"run_id": run_id, "project": record["project"], "agent_id": agent_id, "since": now_text(),
                      "seen_at": 0})
        del data["locks"][name]
        store.write_json(locks_path(), data)
    return record


def waiting_rows(rank=None) -> dict:
    """{lock name: queue entries still looking, first in line first}"""
    with store.locked(locks_path()):
        data = read_locks()
    now = time.time()
    rows = {name: [entry for entry in sorted(queue, key=rank or (lambda _entry: 0))
                   if now - entry["seen_at"] <= WAITER_FRESH_SECONDS]
            for name, queue in data.get("queues", {}).items()}
    return {name: entries for name, entries in rows.items() if entries}


def release(name: str, run_id: str, agent_id: str, is_lead: bool):
    """The holder, or the lead of the holder's run > the freed record; anything else is refused. A free lock is not an error"""
    name = held_slot(name, run_id, agent_id)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None:
            return {}
        if record["run_id"] != run_id or not (record["agent_id"] == agent_id or is_lead):
            return Refusal("lock_not_yours", {"name": name, "holder_run": record["run_name"] or record["run_id"],
                                              "holder_agent": record["agent_id"]})
        del data["locks"][name]
        store.write_json(locks_path(), data)
    return record


def record_of(name: str) -> Optional[dict]:
    with store.locked(locks_path()):
        return read_locks()["locks"].get(normalise_lock_name(name))


def claim_idle_look(name: str) -> Optional[dict]:
    """The record, when its holder is due for a look (one of all the waiters gets it), else None"""
    name = normalise_lock_name(name)
    now = time.time()
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or now - record.get("looked_at", 0) < IDLE_LOOK_SECONDS:
            return None
        # Nobody looked for a while (no waiters): what happened in between is unknown, so the clock starts again
        if now - record.get("looked_at", 0) > 3 * IDLE_LOOK_SECONDS:
            record.pop("idle_since", None)
        record["looked_at"] = now
        store.write_json(locks_path(), data)
    return record


def claim_ended_look(name: str) -> bool:
    """True for the one caller that is to ask the app about the holder now"""
    name = normalise_lock_name(name)
    now = time.time()
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or now - record.get("ended_looked_at", 0) < ENDED_LOOK_SECONDS:
            return False
        record["ended_looked_at"] = now
        store.write_json(locks_path(), data)
    return True


def note_holder_state(name: str, grant: int, state: Optional[str]) -> None:
    """What the app says about the holder now: "ended" for good, "closed" (resumable) or None (neither, or no answer)
    Kept on the record, so whoever is first in line takes it at its next look
    """
    name = normalise_lock_name(name)
    now = time.time()
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or record["grant"] != grant:
            return
        if state == "closed":
            since = record.setdefault("closed_since", now)
            if now - since >= CLOSED_CONFIRM_SECONDS:
                record.update(is_holder_ended=True, is_holder_resumable=True)
        else:
            for key in ("closed_since", "is_holder_ended", "is_holder_resumable"):
                record.pop(key, None)
            if state == "ended":
                record["is_holder_ended"] = True
        store.write_json(locks_path(), data)


def lost_in(run_id: str) -> list:
    """Agents of this run still to be told that a lock of theirs passed on"""
    with store.locked(locks_path()):
        data = read_locks()
    return sorted({entry["agent_id"] for entry in data.get("lost", []) if entry["run_id"] == run_id})


def pop_lost(run_id: str, agent_id: str) -> list:
    """The lock names this agent lost, each handed out once"""
    with store.locked(locks_path()):
        data = read_locks()
        mine = [entry for entry in data.get("lost", []) if (entry["run_id"], entry["agent_id"]) == (run_id, agent_id)]
        if mine:
            data["lost"] = [entry for entry in data["lost"] if entry not in mine]
            store.write_json(locks_path(), data)
    return sorted({entry["name"] for entry in mine})


def unwatched_places(run_id: str) -> list:
    """(lock name, queue entry) of this run's places that no wait is looking at now"""
    with store.locked(locks_path()):
        data = read_locks()
    now = time.time()
    return [(name, entry) for name, queue in sorted(data.get("queues", {}).items()) for entry in queue
            if entry["run_id"] == run_id and now - entry["seen_at"] > WAITER_FRESH_SECONDS]


def waiting_of(run_id: str, agent_id: str) -> list:
    """(lock name, waiting since in epoch seconds) of every queue this agent still looks at"""
    with store.locked(locks_path()):
        data = read_locks()
    now = time.time()
    return [(name, _epoch_of(entry.get("since"), now)) for name, queue in sorted(data.get("queues", {}).items()) for entry in queue
            if (entry["run_id"], entry["agent_id"]) == (run_id, agent_id) and now - entry["seen_at"] <= WAITER_FRESH_SECONDS]


def _epoch_of(text, fallback: float) -> float:
    """A saved timestamp as epoch seconds; fallback when it cannot be read"""
    moment = parse_timestamp(text)
    return moment.timestamp() if moment else fallback


def claim_runner(name: str, grant: int, pid: int) -> bool:
    """This process runs its command under the grant; False while another living one does"""
    name = _slot_of_grant(name, grant)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or record["grant"] != grant:
            return False
        runner = record.get("runner")
        if runner and runner != pid and proc.pid_alive(runner):
            return False
        record["runner"] = pid
        store.write_json(locks_path(), data)
    return True


def end_run(name: str, run_id: str, agent_id: str, pid: int) -> bool:
    """The command ended: the lock it was run under is freed unless taken explicitly; True when it stays held"""
    name = held_slot(name, run_id, agent_id)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or (record["run_id"], record["agent_id"]) != (run_id, agent_id) or record.get("runner") != pid:
            return False
        is_kept = record.get("is_kept", True)
        if is_kept:
            record["runner"] = None
        else:
            del data["locks"][name]
        store.write_json(locks_path(), data)
    return is_kept


def renew_in_use(name: str, grant: int) -> None:
    """The holder was seen using it: the lease moves on, never back"""
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or record["grant"] != grant:
            return
        record["lease_until"] = max(record["lease_until"], lease_end_text(record.get("minutes") or 30))
        record["seen_at"] = record["used_at"] = time.time()
        store.write_json(locks_path(), data)


def claim_notice(name: str, grant: int, notice: str) -> bool:
    """True the first time this notice is asked for on this grant"""
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or record["grant"] != grant or notice in record.get("told", []):
            return False
        record.setdefault("told", []).append(notice)
        store.write_json(locks_path(), data)
    return True


def note_idle(name: str, grant: int, is_working: bool) -> float:
    """Keeps the start of the holder's idle time; returns how many seconds it has been idle"""
    name = normalise_lock_name(name)
    now = time.time()
    with store.locked(locks_path()):
        data = read_locks()
        record = data["locks"].get(name)
        if record is None or record["grant"] != grant:
            return 0
        if is_working:
            record.pop("idle_since", None)
        else:
            record.setdefault("idle_since", now)
        store.write_json(locks_path(), data)
    return 0 if is_working else now - record["idle_since"]


def held_by(run_id: str, agent_id: str) -> list:
    """Names this agent holds"""
    with store.locked(locks_path()):
        data = read_locks()
    return [name for name, record in data["locks"].items() if (record["run_id"], record["agent_id"]) == (run_id, agent_id)]


def _look_in_queue(queue: list, holder: Holder) -> None:
    entry = next((item for item in queue if (item["run_id"], item["agent_id"]) == (holder.run_id, holder.agent_id)), None)
    if entry is None:
        entry = {"run_id": holder.run_id, "project": holder.project, "agent_id": holder.agent_id, "since": now_text()}
        queue.append(entry)
    entry["seen_at"] = time.time()


def _first_waiter(queue: list, is_stopped, rank=None) -> Optional[dict]:
    """Of the waiters that still look and can work: the lowest rank, the oldest among equals"""
    now = time.time()
    able = [entry for entry in queue if now - entry["seen_at"] <= WAITER_FRESH_SECONDS
            and not (is_stopped and is_stopped(entry["project"], entry["run_id"], entry["agent_id"]))]
    return min(able, key=rank) if rank and able else next(iter(able), None)


def held() -> list:
    """Every lock that is held now, stale ones marked"""
    with store.locked(locks_path()):
        data = read_locks()
    return [{"name": name, **record, "is_stale": has_passed(record["lease_until"])}
            for name, record in sorted(data["locks"].items())]


def locks_path():
    return work_dir(store.SKILL_FOLDER_NAME) / FILE_NAME


def read_locks() -> dict:
    """Locks and waiters of closed or removed runs are dropped as they are read, and seats whose task is over"""
    data = store.read_json(locks_path(), {"last_grant": 0, "locks": {}})
    # Before the seats are judged: their holder is compared with the ledger, which reads full ids
    _with_full_ids(data)
    live = {}
    for name, record in data["locks"].items():
        is_live_external = record.get("is_external") and not has_passed(record["lease_until"])
        if is_live_external or (_is_run_open(record["project"], record["run_id"])
                                and (not record.get("task_id") or model_seats.refresh(record))):
            record["waiting"] = [entry for entry in record["waiting"] if _is_run_open(entry["project"], entry["run_id"])]
            live[name] = record
    data["locks"] = live
    return data


def _with_full_ids(data: dict) -> None:
    """Ids stored short read as the full ones; a queue that then holds one agent twice keeps its first place"""
    records = list(data["locks"].values())
    for entry in [*records, *data.get("lost", [])]:
        entry["agent_id"] = agent_ids.expand(entry["agent_id"])
    for entries in [*data.get("queues", {}).values(), *(record["waiting"] for record in records)]:
        kept: dict = {}
        for entry in entries:
            entry["agent_id"] = agent_ids.expand(entry["agent_id"])
            first = kept.setdefault((entry["run_id"], entry["agent_id"]), entry)
            if first is not entry and "seen_at" in entry:
                first["seen_at"] = max(first.get("seen_at", 0), entry["seen_at"])
        entries[:] = kept.values()


def similar_name(name: str) -> Optional[str]:
    """A name in use that a new one resembles (a typo makes a second lock beside the real one), else None
    Names with a colon (device:, release:, model:) name different things and are left alone
    """
    name = normalise_lock_name(name)
    with store.locked(locks_path()):
        data = read_locks()
    used = {*data["locks"], *(queued for queued, entries in data.get("queues", {}).items() if entries)}
    if name in used or ":" in name:
        return None
    plain = sorted(other for other in used if ":" not in other and "/" not in other)
    extended = [other for other in plain if other.startswith(name + "-") or name.startswith(other + "-")]
    return next(iter(extended or difflib.get_close_matches(name, plain, 1, SIMILAR_NAME_RATIO)), None)


def _is_run_open(project: str, run_id: str) -> bool:
    run = store.run_dir(project, run_id)
    return run.is_dir() and store.closed_at_of(run) is None


def _add_waiter(record: dict, holder: Holder) -> None:
    if any((entry["run_id"], entry["agent_id"]) == (holder.run_id, holder.agent_id) for entry in record["waiting"]):
        return
    record["waiting"].append({"run_id": holder.run_id, "project": holder.project, "agent_id": holder.agent_id,
                              "since": now_text()})
