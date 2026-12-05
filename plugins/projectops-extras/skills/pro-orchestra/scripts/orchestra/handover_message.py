"""Texts a handover hands out: the successor's first message and the usage-guard wait command
Both are plain command lines for an agent to run or paste; nothing here runs them
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import usage
from .brief import cli_command


def successor_message(run: Path, reason: str, successor_alias: Optional[str], model: Optional[str], handoff_path: Path,
                      is_manual: bool, notes: Sequence[str]) -> str:
    """The first text the new lead session gets: take the role, read the handoff, tell the user"""
    orchestra = cli_command()
    profile_flag = f" --profile {quoted(successor_alias)}" if successor_alias else ""
    where = f"on profile {successor_alias}" if successor_alias else "on the same account as this lead"
    lines = []
    if is_manual:
        lines += [f"No agent runtime here can open a session: open a new session {where} yourself and give it the text below.", ""]
    lines += [
        f"You are the new lead of orchestra run {run.name}. The previous lead hands over ({reason}).",
        f"1. First command, before anything else: {orchestra} lead take --run {run.name}{profile_flag}",
        "   (it reads your agent id and session id from PASEO_AGENT_ID and CLAUDE_CODE_SESSION_ID; "
        "pass --agent-id and --session when your runtime shows other ids)",
        f"2. It prints the handoff (also saved in {handoff_path}). Read it, then run {orchestra} status --run {run.name} "
        "for the live state.",
        "3. From then on you are the lead: answer the user and show them the notice lead take prints. "
        "Send nothing back to the previous lead.",
    ]
    if model:
        lines.append(f"4. Work on the model {model}.")
    if notes:
        lines.append(f"Notes: {'; '.join(notes)}")
    return "\n".join(lines)


def wait_command(profile_alias: str) -> str:
    """usage-guard wait for one profile: sleeps until it is free, then answers once (needs no other session)"""
    cli_path = usage.find_usage_cli()
    if cli_path is None:
        return f"{usage.USAGE_CLI_FILE_NAME} wait --profile {quoted(profile_alias)}"
    return f"{quoted(sys.executable)} {quoted(str(cli_path))} wait --profile {quoted(profile_alias)}"


def quoted(text: str) -> str:
    """One command-line word, quoted for this OS's shell"""
    return subprocess.list2cmdline([text]) if os.name == "nt" else shlex.quote(text)
