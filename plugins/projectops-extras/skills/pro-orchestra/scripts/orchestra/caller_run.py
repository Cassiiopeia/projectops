"""A worker that claimed with its session id names neither its run nor itself again: both are found from the session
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


def run_id_for_caller(project_key: str) -> Optional[str]:
    """The current run of this project, unless the caller is a worker of exactly one other project's current run only"""
    own_run_id = store.current_run_id(project_key)
    if own_run_id and worker_agent_id(store.run_dir(project_key, own_run_id)):
        return own_run_id
    others = []
    for key in store.project_keys_with_current_run():
        run_id = store.current_run_id(key) if key != project_key else None
        if run_id and worker_agent_id(store.run_dir(key, run_id)):
            others.append(run_id)
    return others[0] if len(others) == 1 else own_run_id
