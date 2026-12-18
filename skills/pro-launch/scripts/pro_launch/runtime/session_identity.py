"""Telling apart the agent session that made this call — single source shared by web tab ownership (#878) · device ownership (#925).

Sessions are told apart by LAUNCH_SESSION > CLAUDE_CODE_SESSION_ID > CODEX_SESSION_ID > CODEX_THREAD_ID > PI_SESSION_ID > PASEO_AGENT_ID > ORCA_TERMINAL_HANDLE.
With none of them, every session uses the same name (anonymous).
"""
from __future__ import annotations

import os

from common import device_lock_bridge

# Env vars that tell sessions apart (earlier wins). Value given directly > Claude Code > Codex · Pi · Paseo · Orca (the orchestra lock record keeps the same ids)
SESSION_ENV_VARS = ("LAUNCH_SESSION", "CLAUDE_CODE_SESSION_ID", "CODEX_SESSION_ID", "CODEX_THREAD_ID", "PI_SESSION_ID",
                    "PASEO_AGENT_ID", "ORCA_TERMINAL_HANDLE")
ANONYMOUS_SESSION = "anonymous"


def session_identity() -> str:
    return next((os.environ[var].strip() for var in SESSION_ENV_VARS if (os.environ.get(var) or "").strip()),
                ANONYMOUS_SESSION)


def session_ids() -> list:
    """Every id the environment gives this session (the orchestra lock record may list any of them)"""
    return device_lock_bridge.caller_ids(SESSION_ENV_VARS)
