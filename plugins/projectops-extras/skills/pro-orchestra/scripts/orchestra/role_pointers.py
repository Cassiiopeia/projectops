"""Role pointers of one roster: roles.<role> names the agent that holds the role, with the holders before it
Plain functions on the roles and agents dicts that roster.py changes under its file lock; nothing here locks or writes
"""
from __future__ import annotations

from typing import Optional

from .defaults import LEAD_ROLE_NAME
from .leases import now_text
from .refusal import Refusal


def point_role_at_agent(roles: dict, agents: dict, role: str, agent_id: str, agent: dict) -> None:
    """roles.<role> points at the agent (runtime, profile and session read from its entry)
    An earlier other holder moves to the role's history and loses the role; the same holder keeps its since time
    """
    now = now_text()
    previous = roles.get(role)
    is_same_holder = bool(previous) and previous.get("agent_id") == agent_id
    history = _history_of(previous)
    if previous and not is_same_holder:
        history.append(_history_entry(previous, now))
        _take_role_from_agent(agents, previous.get("agent_id"), role)
    agent["role"] = role
    roles[role] = {"agent_id": agent_id, "session_id": agent.get("session_id"), "runtime": agent.get("runtime"),
                   "profile": agent.get("profile"), "since": previous.get("since") if is_same_holder else now,
                   "history": history}
    if role == LEAD_ROLE_NAME:
        roles[role]["term"] = _next_term(previous, is_same_holder)


def _next_term(previous: Optional[dict], is_same_holder: bool) -> int:
    """1 for the first lead, one more for every new holder (a lead seated before terms existed counts as 1)"""
    if not previous:
        return 1
    term = previous.get("term")
    term = term if isinstance(term, int) else 1
    return term if is_same_holder else term + 1


def _history_of(holder: Optional[dict]) -> list:
    """Earlier holders of a role, oldest first (a copy; empty when there are none or the entry is hand-edited)"""
    history = holder.get("history") if holder else None
    return list(history) if isinstance(history, list) else []


def _history_entry(holder: dict, until: str) -> dict:
    return {"agent_id": holder.get("agent_id"), "session_id": holder.get("session_id"), "runtime": holder.get("runtime"),
            "profile": holder.get("profile"), "until": until}


def _take_role_from_agent(agents: dict, agent_id: Optional[str], role: str) -> None:
    """The displaced holder keeps its entry (and session) but no longer carries the role"""
    displaced = agents.get(agent_id)
    if displaced is not None and displaced.get("role") == role:
        displaced["role"] = None


def follow_agent_session(roles: dict, agent_id: str, session_id: str) -> None:
    """A role pointer holds a copy of its holder's session (status reads it there)"""
    for holder in roles.values():
        if holder.get("agent_id") == agent_id:
            holder["session_id"] = session_id


def lead_role_refusal(roles: dict, role: Optional[str], agent_id: str) -> Optional[Refusal]:
    """role_held when a child asks for the lead role while another agent holds it (only lead take hands it over)"""
    holder = roles.get(role) if role == LEAD_ROLE_NAME else None
    holder_id = holder.get("agent_id") if holder else None
    return Refusal("role_held", {"role": role, "agent_id": holder_id}) if holder_id not in (None, agent_id) else None
