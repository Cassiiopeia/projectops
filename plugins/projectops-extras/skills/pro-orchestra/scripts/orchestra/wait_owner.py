"""Who a finished wait wakes: the agent that started it, else the lead seated now with the reason"""
from __future__ import annotations

from pathlib import Path

from . import roster, runtimes, seat
from .defaults import LEAD_ROLE_NAME


def lead_command(run: Path, text: str) -> list | None:
    """Command line that wakes the current lead. None without a seated lead or a runtime that can be told from outside"""
    holder = seat.holder_entry(run)
    if holder is None:
        return None
    agent = roster.agent_by_id(run, holder["agent_id"])
    if agent is None or not agent.runtime:
        return None
    return runtimes.wake_command(agent.runtime, agent.runtime_ref or holder["agent_id"], text)


def worker_of(run: Path, owner_agent_id: str | None):
    """The roster entry of an owner that is a worker; None for the lead, an earlier lead or an unknown id"""
    holder = seat.holder_entry(run) or {}
    if not owner_agent_id or owner_agent_id == holder.get("agent_id"):
        return None
    agent = roster.agent_by_id(run, owner_agent_id)
    # An earlier lead's wait moves with the seat
    earlier = {entry.get("agent_id") for entry in (roster.snapshot(run)["roles"].get(LEAD_ROLE_NAME) or {}).get("history", [])}
    return None if agent is None or agent.role == LEAD_ROLE_NAME or owner_agent_id in earlier else agent


def why_unreachable(run: Path, agent) -> str | None:
    """Why this worker cannot be woken; None when a message should reach it"""
    from . import lock_holders  # it imports wait_commands, which imports this module

    if lock_holders.is_limit_stopped(run, agent.agent_id):
        return "it is stopped at its usage limit"
    runtime = runtimes.get(agent.runtime) if agent.runtime else None
    if runtime is None or runtime.wake_command(agent.runtime_ref or agent.agent_id, "probe") is None:
        return "its app cannot be messaged from outside"
    states = runtime.live_states()
    if isinstance(states, dict) and (agent.runtime_ref or agent.agent_id) not in states:
        return "its session has ended"
    return None


def command_for(run: Path, owner_agent_id: str | None, text: str) -> list | None:
    """Wake command of the owner: the worker itself, or the lead for the lead's own waits"""
    agent = worker_of(run, owner_agent_id)
    if agent is None:
        return lead_command(run, text)
    return None if why_unreachable(run, agent) else runtimes.wake_command(agent.runtime, agent.runtime_ref or agent.agent_id, text)
