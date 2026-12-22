"""A worker that claimed with its session id names not itself again: its agent id is found from the session (run_lookup finds the run)
Only registered workers: for the lead and for a session nobody knows, every command behaves as with no lookup
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import roster, store
from .caller_identity import environment_runtime_agent_id, environment_session_id
from .defaults import LEAD_ROLE_NAME


def worker_agent_id(run: Path) -> Optional[str]:
    """The caller's agent id when the run knows its session (or runtime agent id) as a worker, else None"""
    session_id = environment_session_id()
    agent = roster.resolve_session(run, session_id) if session_id else None
    if agent is None:
        agent_id = environment_runtime_agent_id()
        agent = roster.agent_by_id(run, agent_id) if agent_id else None
    return agent.agent_id if agent and agent.role != LEAD_ROLE_NAME else None
