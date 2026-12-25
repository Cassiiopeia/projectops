"""Texts a handover hands out: the successor's first message and the usage-guard wait command
Both are plain command lines for an agent to run or paste; nothing here runs them
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional, Sequence

from . import runtimes, usage
from .brief import cli_command
from .caller_identity import agent_id_env_text, session_id_env_text
from .shell_words import quoted


CODEX_PROVIDER = "codex"
# What a Codex lead lacks compared with the Claude Code lead whose run it takes over
CODEX_LEAD_NOTE = ("You run in Codex: the old lead's in-process (Agent tool) workers cannot be reached, so dispatch their "
                   "tasks again. Trust the projectops-extras hooks once (/hooks) before the first command.")


def successor_message(run: Path, reason: str, successor_alias: Optional[str], model: Optional[str], handoff_path: Path,
                      is_manual: bool, notes: Sequence[str], repo_root: Optional[Path] = None, provider: Optional[str] = None) -> str:
    """The first text the new lead session gets: where to work, take the role, read the handoff, tell the user"""
    orchestra = cli_command()
    run_flag = f"--run {quoted(run.name)}"
    profile_flag = f" --profile {quoted(successor_alias)}" if successor_alias else ""
    where = f"on profile {successor_alias}" if successor_alias else "on the same account as this lead"
    lines = []
    if is_manual:
        lines += [f"No agent runtime here can open a session: open a new session {where} yourself and give it the text below.", ""]
    lines += [
        f"You are the new lead of orchestra run {run.name}. The previous lead hands over ({reason}).",
        f"Work in {repo_root}." if repo_root else "Work inside the run's repo.",
        f"1. First command, before anything else: {orchestra} lead take {run_flag}{profile_flag}",
        f"   (it reads your agent id from {agent_id_env_text()} and your session id from {session_id_env_text()}; "
        "pass --agent-id and --session when your runtime shows other ids)",
        f"2. It prints the handoff (also saved in {handoff_path}). Read it, then run {orchestra} status {run_flag} "
        "for the live state.",
        "3. From then on you are the lead: answer the user and show them the notice lead take prints. "
        "Send nothing back to the previous lead.",
    ]
    if model:
        lines.append(f"4. Work on the model {model}.")
    if provider == CODEX_PROVIDER:
        lines.append(CODEX_LEAD_NOTE)
    if notes:
        lines.append(f"Notes: {'; '.join(notes)}")
    return "\n".join(lines)


def resume_command(run: Path, profile_alias: str, provider: Optional[str]) -> Optional[str]:
    """The calling runtime's scheduled wake-up of the lead (usage-guard check as its gate), None when it has none"""
    cli_path = usage.find_usage_cli()
    if cli_path is None:
        return None
    usage_check = f"{quoted(sys.executable)} {quoted(str(cli_path))} check --profile {quoted(profile_alias)} --exit-code"
    return runtimes.resume_schedule_command(run.name, profile_alias, provider, cli_command(), usage_check)


def wait_command(profile_alias: str) -> str:
    """usage-guard wait for one profile: sleeps until it is free, then answers once (needs no other session)"""
    cli_path = usage.find_usage_cli()
    if cli_path is None:
        return f"{usage.USAGE_CLI_FILE_NAME} wait --profile {quoted(profile_alias)}"
    return f"{quoted(sys.executable)} {quoted(str(cli_path))} wait --profile {quoted(profile_alias)}"
