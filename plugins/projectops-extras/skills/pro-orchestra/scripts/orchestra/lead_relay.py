"""Lead stopped, its account frees up late: an earlier lead on a free account takes the seat
No new session, so the daily successor cap does not apply"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import limit_signals, roster, runtimes
from .defaults import LEAD_ROLE_NAME


def candidates(run: Path, stopped_agent_id: str) -> list:
    """Earlier holders of the lead seat, newest first, that can be reached and have a free account"""
    holder = roster.snapshot(run)["roles"].get(LEAD_ROLE_NAME) or {}
    # The seat already moved on: nobody is asked to take it from a working lead
    if holder.get("agent_id") != stopped_agent_id:
        return []
    found, seen = [], {stopped_agent_id}
    for earlier in reversed(holder.get("history") or []):
        agent_id = earlier.get("agent_id")
        if agent_id in seen:
            continue
        seen.add(agent_id)
        agent = roster.agent_by_id(run, agent_id)
        if agent is None or not limit_signals.is_account_free(agent.profile):
            continue
        runtime = runtimes.get(agent.runtime or "")
        ended = runtime.ended_refs() if runtime else None
        if runtime is None or (ended is not None and (agent.runtime_ref or agent_id) in ended):
            continue
        found.append(agent)
    return found


def take_over_text(run_name: str, stopped_profile: Optional[str]) -> str:
    return (f"The lead of run {run_name} stopped at its usage limit ({stopped_profile}) and your account is free. "
            f"Take over now: orchestra_cli.py lead take --force --reason 'usage limit' --run {run_name}, "
            f"then lead inbox --run {run_name}. Do not repeat work that is already done.")
