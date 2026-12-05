"""Who may complete or end a handover: the named successor takes the lead, the lead (or the wait time) ends a pause
not_successor refuses a lead take nobody asked for; resume_not_allowed refuses a lead resume by a caller who may not end the pause
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import lead_state, roster
from .defaults import LEAD_ROLE_NAME
from .leases import has_passed
from .refusal import Refusal


def takeover_refusal(run: Path, agent_id, profile: Optional[str]) -> Optional[Refusal]:
    """None when the caller is the first lead (nobody is displaced), the lead again, or on the profile the handover waits for
    A self-refresh names the lead's own profile; a handover that names no profile accepts any caller
    """
    # A missing agent id is refused by the roster with its own code
    if not isinstance(agent_id, str) or not agent_id.strip():
        return None
    lead = roster.who(run, LEAD_ROLE_NAME)
    if lead is None or is_lead(lead, agent_id):
        return None
    state = lead_state.read_state(run)
    recorded_successor = state.get("successor") if state else None
    problem = _takeover_problem(state, recorded_successor, profile)
    if problem is None:
        return None
    return Refusal("not_successor", {"agent_id": agent_id, "profile": profile, "recorded_successor": recorded_successor,
                                     "problem": problem})


def _takeover_problem(state: Optional[dict], recorded_successor: Optional[str], profile: Optional[str]) -> Optional[str]:
    if state is None:
        return "no handover is recorded"
    if state["state"] != lead_state.STATE_AWAITING_LEAD:
        return "the lead is at a save point and has asked for no successor"
    if recorded_successor and recorded_successor != profile:
        return f"the handover waits for a session on profile {recorded_successor}, not {profile or 'an unnamed profile'}"
    return None


def resume_refusal(run: Path, caller_id: Optional[str]) -> Optional[Refusal]:
    """None when the pause may end: the caller is the lead, no lead is in the roster, or the recorded wait time has passed"""
    state = lead_state.read_state(run)
    if state is None:
        return None
    lead = roster.who(run, LEAD_ROLE_NAME)
    if lead is None or is_lead(lead, caller_id) or has_passed(state.get("resume_after")):
        return None
    return Refusal("resume_not_allowed", {"agent_id": caller_id, "state": state["state"], "resume_after": state.get("resume_after")})


def is_lead(lead: Optional[roster.AgentRef], caller_id: Optional[str]) -> bool:
    """The caller's id is the lead's agent id or its bound session id"""
    return lead is not None and bool(caller_id) and caller_id in (lead.agent_id, lead.session_id)
