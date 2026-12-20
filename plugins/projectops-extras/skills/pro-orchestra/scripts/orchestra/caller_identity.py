"""Who the calling session is, as its environment says: agent id, session id and runtime name
lead take, lead resume and init read it here once; the environment variable names live in the runtime adapters
"""
from __future__ import annotations

from typing import Optional

from . import device_lock_bridge, runtimes

# Environment variable of the Claude Code session id (the worker brief and help texts use the same name)
SESSION_ID_ENV = runtimes.SESSION_ID_ENV
# pro-launch's own session variable (a session may set it by hand)
LAUNCH_SESSION_ENV = "LAUNCH_SESSION"


def environment_agent_id() -> Optional[str]:
    """The agent id the caller's runtime sets, else the Claude Code session id"""
    return runtimes.caller_agent_id()


def environment_runtime_agent_id() -> Optional[str]:
    """Only the agent id the caller's runtime sets (no session id fallback)"""
    return runtimes.caller_runtime_agent_id()


def environment_session_id() -> Optional[str]:
    return runtimes.caller_session_id()


def environment_ids() -> list:
    """Every id the environment gives the caller (recorded on a lock, so pro-launch tells the holder's own session)"""
    return device_lock_bridge.caller_ids((LAUNCH_SESSION_ENV, *runtimes.caller_id_env_names()))


def environment_runtime() -> Optional[str]:
    """Name of the runtime the caller runs in, else unknown"""
    runtime = runtimes.caller_runtime()
    return runtime.name if runtime else None


def known_agent_id(run) -> Optional[str]:
    """The caller's id as the run's roster knows it: the runtime's own id, else the session id; the first one when neither is known
    (a lead registered by session id before its runtime set an id of its own still matches)
    """
    from . import roster

    candidates = [candidate for candidate in (environment_runtime_agent_id(), environment_session_id()) if candidate]
    known = next((candidate for candidate in candidates if roster.agent_by_id(run, candidate) is not None), None)
    return known or (candidates[0] if candidates else None)


def session_id_env_text() -> str:
    return runtimes.session_id_env_text()


def agent_id_env_text() -> str:
    """Help text naming where an agent id comes from: $<runtime env> or ..., else the session id variables"""
    names = [f"${name}" for name in runtimes.agent_id_env_names()]
    return f"{' or '.join(names)}, else {session_id_env_text()}" if names else session_id_env_text()
