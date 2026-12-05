"""Who the calling session is, as its environment says: agent id, session id and runtime name
lead take, lead resume and init read the same variables, so the names live here once
"""
from __future__ import annotations

import os
from typing import Optional

# Paseo sets the agent id, Claude Code the session id (the worker brief uses the same names)
AGENT_ID_ENV = "PASEO_AGENT_ID"
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
# Claude Code sets this in every process it starts
CLAUDE_CODE_ENV = "CLAUDECODE"
# Runtime names (runtimes/ registry) for what the environment shows
PASEO_RUNTIME_NAME = "paseo"
CLAUDE_CODE_RUNTIME_NAME = "claude-code"


def environment_agent_id() -> Optional[str]:
    """The Paseo agent id, else the Claude Code session id"""
    return os.environ.get(AGENT_ID_ENV) or os.environ.get(SESSION_ID_ENV) or None


def environment_session_id() -> Optional[str]:
    return os.environ.get(SESSION_ID_ENV) or None


def environment_runtime() -> Optional[str]:
    """paseo when the session is a Paseo agent, claude-code when it is Claude Code alone, else unknown"""
    if os.environ.get(AGENT_ID_ENV):
        return PASEO_RUNTIME_NAME
    return CLAUDE_CODE_RUNTIME_NAME if os.environ.get(CLAUDE_CODE_ENV) or os.environ.get(SESSION_ID_ENV) else None
