"""A verified task whose issue is closed: its clean, pushed worktree is offered to pro-disk-cleanup's remove-worktree
Nothing is removed here; remove-worktree itself refuses in-use trees and backs up before it removes
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .issue_proof import GITHUB_CLI_PATH_ENV
from .projectops_paths import projectops_home

DISK_CLI = Path(__file__).resolve().parents[3] / "pro-disk-cleanup" / "scripts" / "disk_cli.py"
CALL_TIMEOUT_SECONDS = 120


def offer(worktree: Optional[Path], references: list) -> Optional[dict]:
    """{path, issue, is_removable, reason, command}; None without a worktree, an issue, or while any issue is open"""
    if not worktree or not references or not DISK_CLI.is_file():
        return None
    if not all(_is_closed(reference) for reference in references):
        return None
    number = references[0].rsplit("#", 1)[1]
    arguments = [str(DISK_CLI), "remove-worktree", str(worktree), "--closed-issue", number]
    # The dry run skips the idle window: the worker has just finished. The offered command keeps it
    answer = _json_of([sys.executable, *arguments, "--idle-hours", "0"]) or {}
    plan = answer.get("plan") or {}
    reason = None
    if answer.get("code") != "dry_run":
        reason = answer.get("code") or "cannot_check"
    elif plan.get("real_change_count"):
        reason = "uncommitted_changes"
    elif plan.get("unpushed_commit_count") != 0:
        reason = "unpushed_commits"
    return {"path": str(worktree), "issue": references[0], "is_removable": reason is None, "reason": reason,
            "command": None if reason else f"disk_cli.py remove-worktree {worktree} --closed-issue {number} --yes"}


def line(found: dict) -> str:
    if found["is_removable"]:
        return f"worktree of closed {found['issue']} can go (once idle): {found['command']}"
    return f"worktree of closed {found['issue']} is kept ({found['reason']}): {found['path']}"


def _is_closed(reference: str) -> bool:
    """False also when GitHub cannot be asked: an unknown issue keeps its worktree"""
    repository, number = reference.rsplit("#", 1)
    owner, name = repository.split("/", 1)
    cli = os.environ.get(GITHUB_CLI_PATH_ENV) or str(projectops_home() / "bin" / "projectops_cli.py")
    answer = _json_of([sys.executable, cli, "github", "api", "GET", owner, name, f"/repos/{repository}/issues/{number}"])
    data = (answer or {}).get("data")
    return isinstance(data, dict) and data.get("state") == "closed"


def _json_of(command: list) -> Optional[dict]:
    try:
        done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=CALL_TIMEOUT_SECONDS, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        answer = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return answer if isinstance(answer, dict) else None
