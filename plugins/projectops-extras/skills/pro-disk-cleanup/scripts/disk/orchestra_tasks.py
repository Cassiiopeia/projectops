"""Worktrees a live orchestra task still needs: read each open run's ledger and roster"""
from __future__ import annotations

import json
from pathlib import Path

from .projectops_paths import projectops_home

# A task in one of these is over; any other status may still need its files
FINISHED_STATUSES = frozenset({"verified", "cancelled", "split"})


def _read(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _entries(container) -> list:
    """(id, entry) pairs of a ledger or roster block, kept as a dict or a list"""
    if isinstance(container, dict):
        return list(container.items())
    return [(item.get("id") or item.get("agent_id"), item) for item in container or [] if isinstance(item, dict)]


def live_tasks() -> list[dict]:
    """[{run, task, status, issues, worktree}] of every unfinished task in an open run"""
    found = []
    for run in sorted((projectops_home() / "work" / "orchestra").glob("*/runs/*")):
        if _read(run / "run.json").get("open") is False:
            continue
        agents = dict(_entries(_read(run / "roster.json").get("agents")))
        for task_id, task in _entries(_read(run / "ledger.json").get("tasks")):
            if task.get("status") in FINISHED_STATUSES:
                continue
            worktree = (agents.get(task.get("agent_id")) or {}).get("worktree")
            issues = [task.get("issue"), *(task.get("more_issues") or [])]
            found.append({"run": run.name, "task": task_id, "status": task.get("status"),
                          "issues": {str(issue).lower() for issue in issues if issue},
                          "worktree": str(Path(worktree).resolve()) if worktree else None})
    return found


def tasks_of(path: str, repository: str | None, issue_number: int | None, tasks: list[dict]) -> list[dict]:
    """Live tasks of one worktree: registered as its agent's worktree, or working on its branch's issue"""
    resolved = str(Path(path).resolve())
    issue = f"{repository}#{issue_number}".lower() if repository and issue_number else None
    return [{"run": task["run"], "task": task["task"], "status": task["status"]} for task in tasks
            if task["worktree"] == resolved or issue in task["issues"]]
