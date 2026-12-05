"""Orphans: live agents whose parent was found gone > hung under the lead (adopt) or answered with a stop call (stop)
reap.orphans picks the policy; with no lead to take them, an orphan stays under its gone parent and the answer says so
"""
from __future__ import annotations

from pathlib import Path

from . import roster, runtimes
from .defaults import LEAD_ROLE_NAME

ORPHANS_ADOPT = "adopt"
ORPHANS_STOP = "stop"
ORPHAN_POLICIES = (ORPHANS_ADOPT, ORPHANS_STOP)

ACTION_ADOPTED = "adopted"
ACTION_STOP_ORPHAN = "stop_orphan"
ACTION_KEPT_ORPHAN = "kept_orphan"
# Why an orphan stays under its gone parent
REASON_NO_LEAD = "no_lead"
REASON_CANNOT_MOVE = "cannot_move"


def settle(run: Path, policy: str, unknown_agent_ids: set) -> list:
    """Every orphan > adopted, kept (with the reason) or stop call; a row per orphan
    unknown_agent_ids: agents whose lease ran out and whose runtime was not asked yet; they may be gone too, so they wait
    """
    orphans = find(run, unknown_agent_ids)
    if policy == ORPHANS_STOP:
        return [_stop_row(orphan) for orphan in orphans]
    lead = roster.who(run, LEAD_ROLE_NAME)
    lead_id = lead.agent_id if lead is not None and not lead.ended_at else None
    return [_adopt_row(run, orphan, lead_id) for orphan in orphans]


def find(run: Path, unknown_agent_ids: set) -> list:
    """Agents (as roster dicts) that hang under an ended parent, are not ended themselves and are not waiting to be asked"""
    ended_parent_ids = [agent_id for agent_id, entry in roster.snapshot(run)["agents"].items() if entry.get("ended_at")]
    return [child for parent_id in ended_parent_ids for child in roster.children_of(run, parent_id)
            if not child["ended_at"] and child["agent_id"] not in unknown_agent_ids]


def _adopt_row(run: Path, orphan: dict, lead_id) -> dict:
    row = {"agent_id": orphan["agent_id"], "parent": orphan["parent"]}
    if lead_id is None:
        return {"action": ACTION_KEPT_ORPHAN, "reason": REASON_NO_LEAD, **row}
    if not roster.reparent(run, orphan["agent_id"], orphan["parent"], lead_id):
        return {"action": ACTION_KEPT_ORPHAN, "reason": REASON_CANNOT_MOVE, **row}
    return {"action": ACTION_ADOPTED, "to_parent": lead_id, **row}


def _stop_row(orphan: dict) -> dict:
    """The runtime's stop call for the orphan (its own tool id when one was recorded); none when its runtime is unknown"""
    runtime = runtimes.get(orphan["runtime"]) if orphan.get("runtime") else None
    call = runtime.stop_call(orphan.get("runtime_ref") or orphan["agent_id"]) if runtime else None
    return {"action": ACTION_STOP_ORPHAN, "agent_id": orphan["agent_id"], "parent": orphan["parent"],
            "runtime": orphan.get("runtime"), "call": call}
