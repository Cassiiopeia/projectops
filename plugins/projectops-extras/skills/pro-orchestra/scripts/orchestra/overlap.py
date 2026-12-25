"""Held tasks that block a task's files: two tasks may not change the same files, unless an exemption below holds"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import roster
from .scopes import scopes_overlap
from .statuses import HELD_STATUSES

# Kinds that only look (run an app, read, test): they change no files, so they never block or are blocked
READ_ONLY_KINDS = ("verify",)


def conflicting_task_ids(task: dict, tasks: list, agent_id: Optional[str] = None, agent_worktrees: Optional[dict] = None) -> list:
    """Ids of the held tasks whose files the task would share; none when an exemption holds
    Exempt: a task that only reads, a task of the same agent (it works one task at a time), a task in another registered worktree
    agent_id: the agent that takes the task (None when no worker is chosen yet); agent_worktrees: agent id > registered folder
    """
    if is_read_only(task):
        return []
    worktrees = agent_worktrees or {}
    own_worktree = worktrees.get(agent_id) if agent_id else None
    return [other["id"] for other in tasks
            if other["id"] != task["id"] and other["status"] in HELD_STATUSES and not is_read_only(other)
            and not (agent_id and other.get("agent_id") == agent_id)
            and not _is_in_other_worktree(own_worktree, worktrees.get(other.get("agent_id")))
            and scopes_overlap(task["scope"], other["scope"])]


def shared_files(tasks: list, run_repo: str) -> list:
    """Pairs of held tasks of different workers whose files meet in one repository, to show the lead
    Another worktree does not hide a pair here: the two changes still meet at merge
    """
    held = [task for task in tasks if task.get("status") in HELD_STATUSES and not is_read_only(task)]
    return [{"task_ids": [first["id"], second["id"]], "repo": first.get("repo") or run_repo,
             "files": sorted({*first["scope"], *second["scope"]})}
            for position, first in enumerate(held) for second in held[position + 1:]
            if first.get("agent_id") != second.get("agent_id")
            and (first.get("repo") or run_repo) == (second.get("repo") or run_repo)
            and scopes_overlap(first["scope"], second["scope"])]


def is_read_only(task: dict) -> bool:
    """A read-only kind, or a worker on a fixed commit that may not push (no branch)"""
    return task.get("kind") in READ_ONLY_KINDS or (bool(task.get("commit")) and not task.get("branch"))


def registered_worktrees(run: Path) -> dict:
    """agent id > the folder it registered with agent register --worktree (agents that did not register are absent)"""
    agents = roster.snapshot(run)["agents"]
    return {agent_id: entry["worktree"] for agent_id, entry in agents.items() if entry.get("worktree")}


def _is_in_other_worktree(first_folder: Optional[str], second_folder: Optional[str]) -> bool:
    """Both folders known and different: the two tasks edit separate checkouts (they meet at merge, not in the files)"""
    return bool(first_folder and second_folder) and _normalized(first_folder) != _normalized(second_folder)


def _normalized(folder: str) -> str:
    return folder.replace("\\", "/").rstrip("/")
