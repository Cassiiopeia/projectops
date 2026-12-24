"""Roster of one run: roles by name (lead, ...), agents with their parents, session binding
Every change and every read runs under the roster file lock; a change is written back whole
Nothing here takes the ledger lock (ledger.claim holds it while it binds a session)
"""
from __future__ import annotations

import copy
import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Union

from . import agent_ids, role_pointers, store
from .leases import has_passed, is_timestamp_with_zone, now_text
from .refusal import Refusal

# How a registered child runs: in-process sub-agent, separate agent session, long background job
KIND_SUBAGENT = "subagent"
KIND_SESSION = "session"
KIND_JOB = "job"
CHILD_KINDS = (KIND_SUBAGENT, KIND_SESSION, KIND_JOB)
# Kind of an agent that was never registered as a child (the lead, a worker that only claimed)
DEFAULT_AGENT_KIND = KIND_SESSION
# Entry keys only the reaper sets, cleared when the agent claims or registers again
REAPER_MARK_KEYS = ("ended_at", "stop_requested_at")
# Role names go into shell lines of briefs and messages: letters, digits, - and _ only
ROLE_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
# Agent fields a caller may give when binding or registering (the rest are set here)
DETAIL_KEYS = ("role", "runtime", "profile")


@dataclass(frozen=True)
class AgentRef:
    """One agent as the roster knows it (agents.<id> in roster.json, with its id)"""
    agent_id: str
    role: Optional[str] = None
    parent: Optional[str] = None
    kind: Optional[str] = None
    runtime: Optional[str] = None
    profile: Optional[str] = None
    session_id: Optional[str] = None
    transcript: Optional[str] = None
    lease_until: Optional[str] = None
    registered: Optional[str] = None
    # The id the runtime's own tool returned (the Agent tool id of an in-process worker); the entry holds it only once recorded
    runtime_ref: Optional[str] = None
    # Folder the agent works in, when recorded at registration (the reaper hands it to the next worker)
    worktree: Optional[str] = None
    # Set by the reaper when the runtime reported the agent gone; absent while it lives
    ended_at: Optional[str] = None
    # Set by the reaper when it handed out the stop call of an orphan (once per orphan)
    stop_requested_at: Optional[str] = None
    # What the agent or job is, in one line (the lineage hook records the Agent description or the background command)
    label: Optional[str] = None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


# Roles

def set_role(run: Path, role: str, agent_id: str, runtime: Optional[str], profile: Optional[str],
             session_id: Optional[str] = None) -> Union[AgentRef, Refusal]:
    """Name an agent as holder of a role > the previous holder moves to roles.<role>.history and loses the role
    Same agent again only updates its runtime, profile and (when given) session
    """
    refusal = (role_name_refusal(role) or _text_refusal("bad_agent_id", agent_id)
               or _optional_text_refusal(session_id, "bad_session") or _details_refusal(runtime=runtime, profile=profile))
    if refusal:
        return refusal

    def assign(roles: dict, agents: dict) -> Union[AgentRef, Refusal]:
        if session_id is not None:
            conflict = _session_conflict_refusal(agents, session_id, agent_id)
            if conflict:
                return conflict
        agent = _agent_entry(agents, agent_id)
        agent.update({"runtime": runtime, "profile": profile})
        if session_id is not None:
            agent["session_id"] = session_id
            # An agent that moved to a new session keeps that one session in every other role it holds
            role_pointers.follow_agent_session(roles, agent_id, session_id)
        role_pointers.point_role_at_agent(roles, agents, role, agent_id, agent)
        return _ref_of(agent_id, agent)

    return _change_roster(run, assign)


def touch_role(run: Path, role: str) -> None:
    """The holder of a role was seen now"""
    def touch(roles: dict, agents: dict) -> None:
        if isinstance(roles.get(role), dict):
            roles[role]["seen_at"] = now_text()

    _change_roster(run, touch)


def note_replacement(run: Path, role: str, reason: str) -> None:
    """Why the current holder displaced the one before it (kept on that history entry)"""
    def note(roles: dict, agents: dict) -> None:
        history = (roles.get(role) or {}).get("history")
        if history:
            history[-1]["replaced_because"] = reason

    _change_roster(run, note)


def who(run: Path, role: str) -> Optional[AgentRef]:
    """Current holder of a role, or None"""
    def look_up(roles: dict, agents: dict) -> Optional[AgentRef]:
        holder = roles.get(role)
        if not holder or not holder.get("agent_id"):
            return None
        agent = agents.get(holder["agent_id"], {})
        return _ref_of(holder["agent_id"], {**agent, "role": role, "runtime": holder.get("runtime"),
                                            "profile": holder.get("profile"), "session_id": holder.get("session_id")})

    return _read_roster(run, look_up)


# Session binding

def bind_session(run: Path, session_id: str, role_or_agent: str,
                 agent_details: Optional[dict] = None) -> Union[AgentRef, Refusal]:
    """Session > agent: afterwards resolve_session finds the agent, and the role pointer follows when it holds one
    role_or_agent is an agent id, or else a role name (its holder); a session can belong to one agent only
    With agent_details ({role, runtime, profile}) the name is an agent id: its entry is created, or its empty fields filled
    """
    details = agent_details if agent_details is not None else {}
    refusal = (_text_refusal("bad_session", session_id) or _text_refusal("bad_agent_id", role_or_agent)
               or _details_refusal(**{key: details.get(key) for key in DETAIL_KEYS}))
    if refusal:
        return refusal

    def bind(roles: dict, agents: dict) -> Union[AgentRef, Refusal]:
        agent_id = role_or_agent if agent_details is not None else _existing_agent_id(roles, agents, role_or_agent)
        if agent_id is None:
            return Refusal("unknown_agent", {"target": role_or_agent})
        conflict = _session_conflict_refusal(agents, session_id, agent_id)
        if conflict:
            return conflict
        agent = _agent_entry(agents, agent_id)
        _fill_empty_fields(agent, details)
        agent["session_id"] = session_id
        # An agent that claims again is alive, whatever the reaper recorded before
        _forget_reaper_marks(agent)
        role_pointers.follow_agent_session(roles, agent_id, session_id)
        return _ref_of(agent_id, agent)

    return _change_roster(run, bind)


def set_transcript(run: Path, agent_id: str, transcript: str) -> Union[AgentRef, Refusal]:
    """Record the path of an agent's transcript (replaces an earlier one); unknown_agent when the agent is not in the roster"""
    refusal = _text_refusal("bad_agent_id", agent_id) or _text_refusal("bad_transcript", transcript)
    if refusal:
        return refusal

    def record(roles: dict, agents: dict) -> Union[AgentRef, Refusal]:
        if agent_id not in agents:
            return Refusal("unknown_agent", {"target": agent_id})
        agents[agent_id]["transcript"] = transcript
        return _ref_of(agent_id, agents[agent_id])

    return _change_roster(run, record)


def resolve_session(run: Path, session_id: str, lock_timeout_seconds: Optional[float] = None) -> Optional[AgentRef]:
    """Agent a session is bound to, or None
    lock_timeout_seconds: how long to wait for the roster lock (default: the store's); a hook asks for a short wait
    """
    def look_up(roles: dict, agents: dict) -> Optional[AgentRef]:
        agent_id = _session_owner(agents, session_id)
        return None if agent_id is None else _ref_of(agent_id, agents[agent_id])

    return _read_roster(run, look_up, lock_timeout_seconds)


# Lineage

def register_child(run: Path, parent_session_or_agent: str, child: dict,
                   lock_timeout_seconds: Optional[float] = None) -> Union[AgentRef, Refusal]:
    """Record a spawned agent or job under its parent (agent id or bound session id)
    child: {id, kind (subagent|session|job), transcript, lease_until, and optionally role, runtime, profile, session_id, label}
    A role binds at once as in set_role (whois, status, send find the child by it); the lead role is never taken from its holder
    The same parent registering the same child again refreshes it; another parent is refused (lock_timeout_seconds: see resolve_session)
    """
    refusal = _child_refusal(child)
    if refusal:
        return refusal
    child_id = child["id"]

    def attach(roles: dict, agents: dict) -> Union[AgentRef, Refusal]:
        parent_id = _parent_agent_id(agents, parent_session_or_agent)
        if parent_id is None:
            return Refusal("unknown_parent", {"parent": parent_session_or_agent})
        if _is_self_or_ancestor(agents, child_id, parent_id):
            return Refusal("parent_cycle", {"agent_id": child_id, "parent": parent_id})
        current_parent = agents.get(child_id, {}).get("parent")
        if current_parent not in (None, parent_id):
            return Refusal("child_already_registered", {"agent_id": child_id, "parent": current_parent})
        if child.get("session_id") is not None:
            conflict = _session_conflict_refusal(agents, child["session_id"], child_id)
            if conflict:
                return conflict
        lead_refusal = role_pointers.lead_role_refusal(roles, child.get("role"), child_id)
        if lead_refusal:
            return lead_refusal
        entry = _agent_entry(agents, child_id)
        entry.update({"parent": parent_id, "kind": child["kind"]})
        _forget_reaper_marks(entry)
        for key in ("role", "runtime", "profile", "session_id", "transcript", "lease_until", "runtime_ref", "worktree", "label"):
            if child.get(key) is not None:
                entry[key] = child[key]
        if child.get("session_id") is not None:
            role_pointers.follow_agent_session(roles, child_id, child["session_id"])
        if child.get("role") is not None:
            role_pointers.point_role_at_agent(roles, agents, child["role"], child_id, entry)
        return _ref_of(child_id, entry)

    return _change_roster(run, attach, lock_timeout_seconds)


def agent_by_id(run: Path, agent_id: str) -> Optional[AgentRef]:
    """The roster entry of an agent id, or None"""
    def look_up(roles: dict, agents: dict) -> Optional[AgentRef]:
        entry = agents.get(agent_id)
        return None if entry is None else _ref_of(agent_id, entry)

    return _read_roster(run, look_up)


def agent_by_runtime_ref(run: Path, runtime_ref: str, lock_timeout_seconds: Optional[float] = None) -> Optional[AgentRef]:
    """The agent recorded with this runtime id (the id the runtime's own tool returned), or None
    lock_timeout_seconds: see resolve_session
    """
    def look_up(roles: dict, agents: dict) -> Optional[AgentRef]:
        agent_id = next((known_id for known_id, entry in agents.items() if entry.get("runtime_ref") == runtime_ref), None)
        return None if agent_id is None else _ref_of(agent_id, agents[agent_id])

    return _read_roster(run, look_up, lock_timeout_seconds)


def snapshot(run: Path) -> dict:
    """{roles, agents} as stored, deep copies read under the lock (a handoff lists them whole)"""
    return _read_roster(run, lambda roles, agents: {"roles": copy.deepcopy(roles), "agents": copy.deepcopy(agents)})


def children_of(run: Path, agent_id: str) -> list:
    """Agents registered directly under agent_id, in registration order (each as an AgentRef dict)"""
    def collect(roles: dict, agents: dict) -> list:
        return [_ref_of(child_id, entry).to_dict() for child_id, entry in agents.items()
                if entry.get("parent") == agent_id]

    return _read_roster(run, collect)


# Agent lease (each returns False when nothing had to change; the file is not written then)

def refresh_agent_lease(run: Path, agent_id: str, lease_until: str) -> bool:
    """heartbeat: the lease an agent registered with moves to lease_until (False: unknown agent, no lease, or ended)"""
    def refresh(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or not entry.get("lease_until") or entry.get("ended_at"):
            return False
        entry["lease_until"] = lease_until
        return True

    return _change_roster(run, refresh)


def end_agent_lease(run: Path, agent_id: str) -> bool:
    """The agent's work is handed in: its lease is cleared, so the reaper stops asking about it (False: unknown agent, no lease)"""
    def end(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or not entry.get("lease_until"):
            return False
        entry["lease_until"] = None
        return True

    return _change_roster(run, end)


# Changes by the reaper (each returns False when nothing had to change; the file is not written then)

def renew_agent_lease(run: Path, agent_id: str, lease_until: str) -> bool:
    """An expired lease of the agent becomes lease_until (False: unknown agent, no lease, or not expired)"""
    def renew(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or not has_passed(entry.get("lease_until")):
            return False
        entry["lease_until"] = lease_until
        return True

    return _change_roster(run, renew)


def retire_agent(run: Path, agent_id: str) -> bool:
    """The runtime reported the agent gone: lease cleared, ended_at set (False: unknown agent, or already ended)"""
    def retire(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or entry.get("ended_at"):
            return False
        entry.update({"lease_until": None, "ended_at": now_text()})
        return True

    return _change_roster(run, retire)


def mark_stop_requested(run: Path, agent_id: str) -> bool:
    """Record that the orphan's stop call was handed out (False: unknown agent, or the call was handed out before)"""
    def mark(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or entry.get("stop_requested_at"):
            return False
        entry["stop_requested_at"] = now_text()
        return True

    return _change_roster(run, mark)


def reparent(run: Path, agent_id: str, expected_parent: str, new_parent: str) -> bool:
    """Hang the agent under new_parent while it still hangs under expected_parent
    False: it moved already, new_parent is not in the roster, or the move would make the agent its own ancestor
    """
    def move(roles: dict, agents: dict) -> bool:
        entry = agents.get(agent_id)
        if entry is None or entry.get("parent") != expected_parent or new_parent not in agents:
            return False
        if _is_self_or_ancestor(agents, agent_id, new_parent):
            return False
        entry["parent"] = new_parent
        return True

    return _change_roster(run, move)


# Lookups inside one roster

def _session_owner(agents: dict, session_id: str) -> Optional[str]:
    return next((agent_id for agent_id, entry in agents.items() if entry.get("session_id") == session_id), None)


def _session_conflict_refusal(agents: dict, session_id: str, agent_id: str) -> Optional[Refusal]:
    """A session belongs to one agent: binding it to another is refused (the owner is named)"""
    owner = _session_owner(agents, session_id)
    if owner is None or owner == agent_id:
        return None
    return Refusal("session_already_bound", {"session_id": session_id, "agent_id": owner})


def _existing_agent_id(roles: dict, agents: dict, role_or_agent: str) -> Optional[str]:
    """Agent id first, then the holder of a role of that name"""
    if role_or_agent in agents:
        return role_or_agent
    holder = roles.get(role_or_agent)
    return holder.get("agent_id") if holder else None


def _parent_agent_id(agents: dict, parent_session_or_agent: str) -> Optional[str]:
    """Agent id first, then the agent a session is bound to"""
    if parent_session_or_agent in agents:
        return parent_session_or_agent
    return _session_owner(agents, parent_session_or_agent)


def _is_self_or_ancestor(agents: dict, candidate_id: str, start_id: str) -> bool:
    """candidate_id is start_id or one of its parents up the chain (bounded by the agent count: a stored loop ends too)"""
    current: Optional[str] = start_id
    for _ in range(len(agents) + 1):
        if current is None:
            return False
        if current == candidate_id:
            return True
        current = agents.get(current, {}).get("parent")
    return False


# Changing entries

def _agent_entry(agents: dict, agent_id: str) -> dict:
    """The agent's entry, created empty when new"""
    if agent_id not in agents:
        agents[agent_id] = {"role": None, "parent": None, "kind": DEFAULT_AGENT_KIND, "runtime": None, "profile": None,
                            "session_id": None, "transcript": None, "lease_until": None, "registered": now_text()}
    return agents[agent_id]


def _forget_reaper_marks(agent: dict) -> None:
    """ended_at and stop_requested_at describe the agent's earlier life"""
    for key in REAPER_MARK_KEYS:
        agent.pop(key, None)


def _fill_empty_fields(agent: dict, details: dict) -> None:
    for key in DETAIL_KEYS:
        if agent.get(key) is None and details.get(key) is not None:
            agent[key] = details[key]


# AgentRef fields that come from the agent's entry (the id is the key)
_REF_FIELD_NAMES = tuple(field.name for field in dataclasses.fields(AgentRef) if field.name != "agent_id")


def _ref_of(agent_id: str, entry: dict) -> AgentRef:
    return AgentRef(agent_id=agent_id, **{key: entry.get(key) for key in _REF_FIELD_NAMES})


# Checks on caller values

def role_name_refusal(role) -> Optional[Refusal]:
    """bad_role unless the role name matches ROLE_NAME_PATTERN"""
    is_valid = isinstance(role, str) and ROLE_NAME_PATTERN.fullmatch(role) is not None
    return None if is_valid else Refusal("bad_role", {"role": str(role)[:60]})


def _text_refusal(code: str, value) -> Optional[Refusal]:
    return None if isinstance(value, str) and value.strip() else Refusal(code)


def _optional_role_name_refusal(role) -> Optional[Refusal]:
    return None if role is None else role_name_refusal(role)


def _optional_text_refusal(value, code: str) -> Optional[Refusal]:
    return None if value is None else _text_refusal(code, value)


def _details_refusal(**fields) -> Optional[Refusal]:
    """role, runtime, profile, runtime_ref, worktree and label are text or absent"""
    bad = sorted(name for name, value in fields.items() if value is not None and not isinstance(value, str))
    return Refusal("bad_agent_field", {"fields": bad}) if bad else None


def _child_refusal(child) -> Optional[Refusal]:
    if not isinstance(child, dict):
        return Refusal("bad_child")
    if child.get("kind") not in CHILD_KINDS:
        return Refusal("bad_kind", {"kind": child.get("kind"), "kinds": list(CHILD_KINDS)})
    transcript = child.get("transcript")
    lease_until = child.get("lease_until")
    return (_text_refusal("bad_agent_id", child.get("id"))
            or _optional_text_refusal(child.get("session_id"), "bad_session")
            or (None if transcript is None or isinstance(transcript, str) else Refusal("bad_transcript"))
            or (None if lease_until is None or is_timestamp_with_zone(lease_until)
                else Refusal("bad_lease_until", {"lease_until": str(lease_until)}))
            or _details_refusal(**{key: child.get(key) for key in DETAIL_KEYS + ("runtime_ref", "worktree", "label")})
            or _optional_role_name_refusal(child.get("role")))


# File access under the lock

def _change_roster(run: Path, change: Callable[[dict, dict], object], lock_timeout_seconds: Optional[float] = None) -> object:
    """Lock > read > change(roles, agents) > write; a Refusal or False from change leaves the file untouched"""
    roster_path = Path(run) / store.ROSTER_FILE_NAME
    with store.locked(roster_path, lock_timeout_seconds):
        roster = store.read_json(roster_path, store.new_roster())
        outcome = change(*_parts_of(roster, roster_path))
        if not isinstance(outcome, Refusal) and outcome is not False:
            store.write_json(roster_path, roster)
        return outcome


def _read_roster(run: Path, read: Callable[[dict, dict], object], lock_timeout_seconds: Optional[float] = None) -> object:
    """Read under the lock > read(roles, agents); the file is not written"""
    roster_path = Path(run) / store.ROSTER_FILE_NAME
    roster = store.read_json_locked(roster_path, store.new_roster(), lock_timeout_seconds)
    return read(*_parts_of(roster, roster_path))


def _parts_of(roster: dict, roster_path: Path) -> tuple:
    roles = roster.setdefault("roles", {})
    agents = roster.setdefault("agents", {})
    if not _is_mapping_of_objects(roles) or not _is_mapping_of_objects(agents):
        raise store.StoreError(f"{roster_path} does not hold objects under 'roles' and 'agents'")
    for short in [key for key in agents if agent_ids.expand(key) != key]:
        full = agent_ids.expand(short)
        # What the full entry knows wins; its blanks are filled from the short one
        current = {key: value for key, value in agents.get(full, {}).items() if value is not None}
        agents[full] = {**agents.pop(short), **current}
    for entry in [*roles.values(), *agents.values()]:
        for key in ("agent_id", "runtime_ref", "parent"):
            if entry.get(key):
                entry[key] = agent_ids.expand(entry[key])
    return roles, agents


def _is_mapping_of_objects(value) -> bool:
    return isinstance(value, dict) and all(isinstance(entry, dict) for entry in value.values())
