"""Lead stopped, its account frees up late: an earlier lead on a free account takes the seat
No new session, so the daily successor cap does not apply"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import handoff_points, limit_signals, roster, runtimes, usage
from .defaults import LEAD_ROLE_NAME


def has_room_to_lead(effective, alias: Optional[str], read: dict) -> bool:
    """False at the handoff point (percent or minutes left), as a new successor is chosen; an unread account passes"""
    window = next((item for item in read.get("profiles", {}).get(alias or "", [])
                   if item["name"] == usage.FIVE_HOUR_WINDOW_NAME), None)
    if window is None:
        return True
    provider, plan = read.get("plans", {}).get(alias, (None, None))
    point = handoff_points.point_of(effective, alias, provider, plan)[0]
    return not handoff_points.is_due(effective, window["percent"], window["minutes_left"], point)


def candidates(run: Path, stopped_agent_id: str, effective, read: dict) -> list:
    """Earlier holders of the lead seat, newest first, that can be reached and have a free account with room to lead"""
    holder = roster.snapshot(run)["roles"].get(LEAD_ROLE_NAME) or {}
    found, seen = [], {stopped_agent_id}
    for earlier in reversed(holder.get("history") or []):
        agent_id = earlier.get("agent_id")
        if agent_id in seen:
            continue
        seen.add(agent_id)
        agent = roster.agent_by_id(run, agent_id)
        if (agent is None or not has_room_to_lead(effective, agent.profile, read)
                or not limit_signals.is_account_free(agent.profile)):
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
