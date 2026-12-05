"""Orphans: live agents whose parent was found gone > hung under the lead (adopt) or answered with a stop call (stop)
reap.orphans picks the policy; with no lead to take them, an orphan stays under its gone parent and the answer says so
A sub-agent or job with no runtime id lives inside its parent's session: it ends with the parent, never adopted or stopped
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import roster, runtimes
from .defaults import LEAD_ROLE_NAME
from .leases import now_text

ORPHANS_ADOPT = "adopt"
ORPHANS_STOP = "stop"
ORPHAN_POLICIES = (ORPHANS_ADOPT, ORPHANS_STOP)

ACTION_ADOPTED = "adopted"
ACTION_STOP_ORPHAN = "stop_orphan"
ACTION_KEPT_ORPHAN = "kept_orphan"
ACTION_ENDED_WITH_PARENT = "ended_with_parent"
# Rows that settle an orphan (a kept orphan stays where it is)
SETTLING_ACTIONS = (ACTION_ADOPTED, ACTION_STOP_ORPHAN, ACTION_ENDED_WITH_PARENT)
# Why an orphan stays under its gone parent
REASON_NO_LEAD = "no_lead"
REASON_CANNOT_MOVE = "cannot_move"


def settle(run: Path, policy: str, unknown_agent_ids: set) -> list:
    """Children living in a gone parent's session end with it; other orphans > adopted, kept (with the reason) or stop call
    unknown_agent_ids: agents whose lease ran out and whose runtime was not asked yet; they may be gone too, so they wait
    stop: an orphan's call is handed out once (stop_requested_at), so the next apply does not list it again
    """
    state = roster.snapshot(run)
    ended_rows = _end_children_of_ended_parents(run, state["agents"])
    orphans = find(state["agents"], unknown_agent_ids)
    if policy == ORPHANS_STOP:
        return ended_rows + [row for row in (_stop_row(run, orphan) for orphan in orphans) if row is not None]
    lead_id = _usable_lead_id(state)
    return ended_rows + [_adopt_row(run, orphan, lead_id) for orphan in orphans]


def find(agents: dict, unknown_agent_ids: set) -> list:
    """Agents (as dicts) of one roster snapshot that hang under an ended parent and are neither ended nor told to stop
    nor waiting to be asked; a child that lives in its parent's session is never one
    """
    return [{"agent_id": agent_id, "parent": entry["parent"], "runtime": entry.get("runtime"),
             "runtime_ref": entry.get("runtime_ref")}
            for agent_id, entry in agents.items()
            if agents.get(entry.get("parent"), {}).get("ended_at") and not entry.get("ended_at")
            and not entry.get("stop_requested_at") and agent_id not in unknown_agent_ids
            and not _lives_in_parent_session(entry)]


def _lives_in_parent_session(entry: dict) -> bool:
    """A sub-agent or job with no id of the runtime's own: nothing can stop it by itself, and it dies with its parent's session"""
    return entry.get("kind") in (roster.KIND_SUBAGENT, roster.KIND_JOB) and not entry.get("runtime_ref")


def _end_children_of_ended_parents(run: Path, agents: dict) -> list:
    """Retire every such child whose parent has ended, nested ones too (a job under a sub-agent under the gone worker)
    agents: the roster snapshot, marked ended for them too, so the orphans found next are judged against the same state
    """
    rows: list = []
    is_progressing = True
    while is_progressing:
        is_progressing = False
        for agent_id, entry in agents.items():
            if not (agents.get(entry.get("parent"), {}).get("ended_at") and not entry.get("ended_at")
                    and _lives_in_parent_session(entry)):
                continue
            entry["ended_at"] = now_text()
            is_progressing = True
            if roster.retire_agent(run, agent_id):
                rows.append({"action": ACTION_ENDED_WITH_PARENT, "agent_id": agent_id, "parent": entry["parent"]})
    return rows


def _usable_lead_id(state: dict) -> Optional[str]:
    """Agent id of the lead role holder, unless it is gone or not in the roster"""
    holder = state["roles"].get(LEAD_ROLE_NAME)
    lead_id = holder.get("agent_id") if holder else None
    return lead_id if lead_id in state["agents"] and not state["agents"][lead_id].get("ended_at") else None


def _adopt_row(run: Path, orphan: dict, lead_id) -> dict:
    row = {"agent_id": orphan["agent_id"], "parent": orphan["parent"]}
    if lead_id is None:
        return {"action": ACTION_KEPT_ORPHAN, "reason": REASON_NO_LEAD, **row}
    if not roster.reparent(run, orphan["agent_id"], orphan["parent"], lead_id):
        return {"action": ACTION_KEPT_ORPHAN, "reason": REASON_CANNOT_MOVE, **row}
    return {"action": ACTION_ADOPTED, "to_parent": lead_id, **row}


def _stop_row(run: Path, orphan: dict) -> Optional[dict]:
    """The runtime's stop call for the orphan (its own tool id when one was recorded); none when its runtime is unknown
    None when another reaper handed the call out first
    """
    if not roster.mark_stop_requested(run, orphan["agent_id"]):
        return None
    runtime = runtimes.get(orphan["runtime"]) if orphan.get("runtime") else None
    call = runtime.stop_call(orphan.get("runtime_ref") or orphan["agent_id"]) if runtime else None
    return {"action": ACTION_STOP_ORPHAN, "agent_id": orphan["agent_id"], "parent": orphan["parent"],
            "runtime": orphan.get("runtime"), "call": call}
