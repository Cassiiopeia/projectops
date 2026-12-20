"""The lead seat: who holds it, its term, and the lock and proof that lead commands need (lead_only=<gate>)
Lock order: seat > messages > ledger > roster or decisions
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from . import caller_identity, ledger, roster, store
from .leases import minutes_since
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .statuses import HELD_STATUSES

SEAT_LOCK_NAME = "seat"
FIRST_TERM = 1

# (args, run) > does this call of the command need the lead seat
Gate = Callable[[object, Path], bool]


def locked(run: Path):
    """Held by lead take and by every lead command, so neither happens in the middle of the other"""
    return store.locked(Path(run) / SEAT_LOCK_NAME)


def holder_entry(run: Path) -> Optional[dict]:
    """roles.lead as saved, None while no lead is seated"""
    entry = roster.snapshot(run)["roles"].get(LEAD_ROLE_NAME)
    return entry if isinstance(entry, dict) and entry.get("agent_id") else None


def term_of(entry: Optional[dict]) -> int:
    """0 without a lead; a lead seated before terms existed counts as the first"""
    if not entry:
        return 0
    term = entry.get("term")
    return term if isinstance(term, int) else FIRST_TERM


def is_alive(entry: dict, lease_minutes: float) -> bool:
    """The holder gave a lead command (or took the seat) within the lease"""
    idle = minutes_since(entry.get("seen_at") or entry.get("since"))
    return idle is not None and idle < lease_minutes


def mark_seen(run: Path, given_term: Optional[int]) -> None:
    """The lead renews its lease with every lead command"""
    entry = holder_entry(run)
    if entry and (given_term == term_of(entry) or _caller_ids() & _ids_of(entry)):
        roster.touch_role(run, LEAD_ROLE_NAME)


def refusal(run: Path, given_term: Optional[int]) -> Optional[Refusal]:
    """None when the caller may give lead commands; not_lead_anymore for an earlier lead, else not_lead"""
    entry = holder_entry(run)
    if entry is None:
        return None
    term = term_of(entry)
    caller_ids = _caller_ids()
    is_holder = bool(caller_ids & _ids_of(entry))
    if given_term == term or (is_holder and given_term is None):
        return None
    was_lead = not is_holder and is_former(entry, caller_ids)
    code = "not_lead_anymore" if was_lead or given_term is not None else "not_lead"
    return Refusal(code, {"lead": entry["agent_id"], "runtime": entry.get("runtime"), "profile": entry.get("profile"),
                          "since": entry.get("since")})


def is_former(entry: Optional[dict], caller_ids: set) -> bool:
    """One of the ids led this run before and does not hold the seat now"""
    if not entry or caller_ids & _ids_of(entry):
        return False
    history = entry.get("history") if isinstance(entry.get("history"), list) else []
    return any(caller_ids & _ids_of(earlier) for earlier in history if isinstance(earlier, dict))


def is_holder(run: Path, caller_ids: set) -> bool:
    """For hooks: is one of these ids (session id, runtime agent id) the lead of the run"""
    entry = holder_entry(run)
    return bool(entry and caller_ids & _ids_of(entry))


def _caller_ids() -> set:
    return {caller_identity.environment_runtime_agent_id(), caller_identity.environment_session_id()} - {None, ""}


def _ids_of(holder: dict) -> set:
    return {holder.get("agent_id"), holder.get("session_id")} - {None, ""}


# Gates

def always(args, run: Path) -> bool:
    return True


def when_sent_by_lead(args, run: Path) -> bool:
    return args.sender_role == LEAD_ROLE_NAME


def unless_task_worker(args, run: Path) -> bool:
    """A worker records the failure of its own task; anyone else needs the seat"""
    task = ledger.get_task(run, args.task_id)
    if isinstance(task, Refusal) or not task.get("agent_id"):
        return True
    return task["agent_id"] not in _caller_ids() | {args.agent_id}


def when_reaper_acts(args, run: Path) -> bool:
    """reap without answers only lists what to ask"""
    return args.observed is not None or args.observed_file is not None


def unless_own_child(args, run: Path) -> bool:
    """A worker registers its own sub-agents and jobs, and records itself (its worktree) without taking a role"""
    caller_ids = _caller_ids()
    if args.parent in caller_ids or (args.id in caller_ids and not args.role):
        return False
    if not args.role and _is_caller_worker(run, args.id, caller_ids):
        return False
    parent = roster.agent_by_id(run, args.parent)
    return parent is None or parent.session_id not in caller_ids


def _is_caller_worker(run: Path, agent_id: str, caller_ids: set) -> bool:
    """agent_id is the worker the caller is: bound to the caller's session, or (the shell policy passes only core
    variables, so no id is visible) the owner of a task it holds
    """
    agent = roster.agent_by_id(run, agent_id)
    if agent is not None and agent.session_id in caller_ids:
        return True
    if caller_ids:
        return False
    return any(task.get("agent_id") == agent_id and task.get("status") in HELD_STATUSES for task in ledger.list_tasks(run))
