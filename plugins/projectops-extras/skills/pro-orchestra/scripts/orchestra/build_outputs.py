"""Build output of verified tasks: what can be removed when the disk fills, and removing it

Offered: folders named like build output, ignored by git, inside the worktree of a verified task (not shared with an
unfinished one), or in the temp folder named after the task (/tmp/<task id>). Global caches are never looked at.
"""
from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path

from . import ledger, reclaim, roster, run_lookup, statuses

BUILD_FOLDER_NAMES = ("build", "DerivedData", ".dart_tool", "target", "dist")
# Folders deep below a worktree that are searched (app/ios/build)
SEARCH_DEPTH = 3
TEMP_ROOT = Path("/tmp")
NOT_SEARCHED = (".git", "node_modules", "Pods", ".venv")
MINIMUM_BYTES = 50 * 1024 * 1024


def removable(run: Path, only_task_id: str | None = None) -> list:
    """[{task_id, path, bytes}] largest first"""
    tasks = ledger.list_tasks(run)
    worktrees = {task["id"]: worktree_of(run, task) for task in tasks}
    busy = {worktrees[task["id"]] for task in tasks if task["status"] != statuses.STATUS_VERIFIED}
    found: dict = {}
    for task in tasks:
        if task["status"] != statuses.STATUS_VERIFIED or only_task_id not in (None, task["id"]):
            continue
        worktree = worktrees[task["id"]]
        folders = [path for path in _build_folders(worktree) if _is_ignored(worktree, path)] if worktree and worktree not in busy else []
        folders += [] if _is_id_in_use_elsewhere(run, task["id"]) else _temp_folders(task)
        for path in folders:
            size = reclaim.measure(path)[0]
            if size >= MINIMUM_BYTES:
                found[str(path)] = {"task_id": task["id"], "path": str(path), "bytes": size}
    return sorted(found.values(), key=lambda entry: -entry["bytes"])


def _is_in_range(run: Path, entry: dict) -> bool:
    """A build output folder inside the task's worktree or its temp folder, the only places removable() looks"""
    path = Path(os.path.realpath(entry["path"]))
    task = next((task for task in ledger.list_tasks(run) if task["id"] == entry.get("task_id")), None)
    if task is None or path.name not in BUILD_FOLDER_NAMES:
        return False
    tops = (worktree_of(run, task), Path(os.path.realpath(TEMP_ROOT / str(task["id"]))))
    return any(top is not None and top in path.parents for top in tops)


def remove(run: Path, entries: list) -> list:
    """The entries that are gone now; a link is never followed, a path out of range is left alone"""
    done = []
    for entry in entries:
        path = Path(entry["path"])
        if not _is_in_range(run, entry):
            continue
        if path.is_dir() and not path.is_symlink():
            try:
                reclaim.remove_path(path)
            except OSError:
                pass  # reported as not removed
        if not path.exists():
            done.append(entry)
    return done


def worktree_of(run: Path, task: dict) -> Path | None:
    agent = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
    return Path(os.path.realpath(agent.worktree)) if agent and agent.worktree else None


def _build_folders(top: Path) -> list:
    found = []
    for folder, names, _ in os.walk(top):
        depth = len(Path(folder).relative_to(top).parts)
        found += [Path(folder) / name for name in names if name in BUILD_FOLDER_NAMES and not (Path(folder) / name).is_symlink()]
        names[:] = [] if depth + 1 >= SEARCH_DEPTH else [
            name for name in names if name not in BUILD_FOLDER_NAMES + NOT_SEARCHED]
    return found


def _is_ignored(worktree: Path, path: Path) -> bool:
    """git ignores it, so it holds no source; anything git cannot answer for is left alone"""
    try:
        return subprocess.run(["git", "-C", str(worktree), "check-ignore", "-q", str(path)], capture_output=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _is_id_in_use_elsewhere(run: Path, task_id: str) -> bool:
    """Task ids repeat across runs, so /tmp/<id> may belong to an unfinished task of another open run"""
    return any(task["id"] == task_id and task["status"] != statuses.STATUS_VERIFIED
               for record in run_lookup.open_runs() if record.path != run for task in ledger.list_tasks(record.path))


def _temp_folders(task: dict) -> list:
    """Build output under /tmp/<task id>, only when that folder was touched after this task was first claimed"""
    top = TEMP_ROOT / str(task["id"])
    claimed = task.get("first_claimed_at")
    if not claimed or not top.is_dir() or top.is_symlink():
        return []
    try:
        if top.stat().st_mtime < datetime.fromisoformat(claimed).timestamp():
            return []
    except (OSError, ValueError):
        return []
    return _build_folders(Path(os.path.realpath(top)))
