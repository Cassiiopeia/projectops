"""Agent session environment that must not leak into a terminal or program the agent opens for the user.

A child process inherits the agent's environment: a CLAUDE_CONFIG_DIR picks the agent's account profile, and
CLAUDE_CODE_CHILD_SESSION turns off transcript saving. One list here feeds `desktop doctor` and the docs recipe.
"""
from __future__ import annotations

import os
import shlex

# Name prefixes set by agent hosts (Claude Code, Paseo, Codex) for their own sessions; a new host is one entry
AGENT_ENV_PREFIXES = ("CLAUDE_", "CLAUDECODE", "PASEO_", "CODEX_")
# Names that select an account or profile, so a sign-in in a child terminal lands in the wrong one
ACCOUNT_SELECTING_ENV_NAMES = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_CHILD_SESSION")


def agent_env_names(environ: dict | None = None) -> list[str]:
    """Agent environment names present now, sorted."""
    environ = os.environ if environ is None else environ
    return sorted(name for name in environ if name.startswith(AGENT_ENV_PREFIXES))


def account_selecting_names(environ: dict | None = None) -> list[str]:
    environ = os.environ if environ is None else environ
    return [name for name in ACCOUNT_SELECTING_ENV_NAMES if environ.get(name)]


def clean_terminal_command(command: str, environ: dict | None = None) -> str:
    """Shell command > the same command in a login-like zsh without the agent's environment.
    Example: env -u CLAUDE_CONFIG_DIR -u PASEO_HOST zsh -ic 'crc'"""
    unset = " ".join(f"-u {name}" for name in agent_env_names(environ))
    return f"env {unset} zsh -ic {shlex.quote(command)}".replace("env  ", "env ")
