"""The model a session that is already running really uses, for dispatch --session under workers.max_model

Read from the session itself first (its transcript), then from its app, then from what the run recorded.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import ledger, runtimes, session_transcript, statuses

# Only the end of a long transcript is read
TAIL_BYTES = 400_000
MODEL_PATTERN = re.compile(rb'"model":"([A-Za-z0-9._:/-]+)"')
CLAUDE_FAMILY_PATTERN = re.compile(r"(?:^|[:-])(haiku|sonnet|opus|fable)(?:-|$)")
# A full id only: the short name a worker gives its own sub-agent call is not what the session runs on
CLAUDE_ID_PREFIX = "claude-"


def of(run: Path, repo_root, agent_id: str, entry: Optional[dict], app=None) -> Optional[str]:
    """app: the runtime to ask when the run has not recorded which one the session belongs to"""
    entry = entry or {}
    found = _from_transcript(entry, repo_root)
    if found:
        return found
    runtime = runtimes.get(entry["runtime"]) if entry.get("runtime") else app
    found = runtime.session_model(entry.get("runtime_ref") or agent_id) if runtime else None
    if found:
        return found
    recorded = [task.get("model") or task.get("worker_model") for task in ledger.list_tasks(run) if task.get("agent_id") == agent_id]
    return entry.get("model") or next((model for model in reversed(recorded) if model), None)


def mismatches(run: Path, repo_root, tasks: list, agents: dict) -> list:
    """Open tasks whose Claude worker runs on another model family than assigned: [{task_id, assigned, running}]

    Only a separate session with a readable transcript can be told apart; everything else is left out.
    """
    rows = []
    for task in tasks:
        assigned = CLAUDE_FAMILY_PATTERN.search(task.get("worker_model") or "")
        entry = agents.get(task.get("agent_id")) or {}
        if not assigned or task.get("status") not in statuses.ACTIVE_STATUSES or entry.get("kind") == "subagent":
            continue
        running = _from_transcript(entry, repo_root, CLAUDE_ID_PREFIX)
        family = CLAUDE_FAMILY_PATTERN.search(running or "")
        if family and family.group(1) != assigned.group(1):
            rows.append({"task_id": task.get("id"), "assigned": task["worker_model"], "running": running})
    return rows


def _from_transcript(entry: dict, repo_root, prefix: str = "") -> Optional[str]:
    path = entry.get("transcript") or session_transcript.find_transcript(entry.get("session_id"), entry.get("profile"), repo_root)
    if not path:
        return None
    try:
        with open(path, "rb") as transcript:
            transcript.seek(0, 2)
            transcript.seek(max(0, transcript.tell() - TAIL_BYTES))
            models = [model for model in MODEL_PATTERN.findall(transcript.read()) if model.startswith(prefix.encode())]
    except OSError:
        return None
    # "<synthetic>" and the like never match the pattern
    return models[-1].decode() if models else None
