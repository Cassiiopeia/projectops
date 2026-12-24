"""A change to saving, deleting, exporting or migrating user data asks for a second reader before the merge
Read from the task's worktree diff; a warning only, never a refusal
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

# Signs of a data change: add one line here for a new kind
DATA_CHANGE_PATHS = re.compile(r"(migration|migrat|export|storage|persist|repository|database)", re.IGNORECASE)
DATA_CHANGE_LINES = re.compile(
    r"(\brmtree\b|\bunlink\(|\brm -rf\b|removeItem|removeSync|deleteSync|deleteById|deleteAll|\.delete\(|"
    r"\bDELETE\s+FROM\b|\bDROP\s+(TABLE|COLUMN)\b|\bTRUNCATE\b)")
# Changes there cannot lose user data
NOT_DATA_PATHS = re.compile(r"(^|/)(docs?|tests?|__tests__)/|\.(md|txt|json|lock)$|(_test|\.test|Test)\.\w+$")
BASE_BRANCHES = ("origin/HEAD", "origin/develop", "origin/main", "origin/master")
# Most files a warning names
FILES_SHOWN = 5


def warning(worktree: Optional[Path], task_id: str, author_id: Optional[str], second_reader: Optional[str]) -> Optional[str]:
    """One line when the change touches user data and nobody but its author read it"""
    reader = (second_reader or "").strip()
    if not worktree or (reader and reader != author_id):
        return None
    files = changed_data_files(worktree)
    if not files:
        return None
    more = len(files) - FILES_SHOWN
    named = ", ".join(files[:FILES_SHOWN]) + (f" and {more} more" if more > 0 else "")
    return (f"{task_id} changes how data is saved, deleted or exported ({named}) and no second reader is recorded: "
            "before the merge, have a worker who did not write it read the diff (verify --second-reader AGENT_ID records it)")


def changed_data_files(worktree: Path) -> list:
    """Files of the branch (since it left the default branch) whose path or changed lines look like a data change"""
    base = next((found for found in (_git(worktree, "merge-base", name, "HEAD") for name in BASE_BRANCHES) if found), None)
    if not base:
        return []
    diff = _git(worktree, "diff", "--unified=0", "--no-renames", "--no-ext-diff", base.strip()) or ""
    found, current = [], None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = line.rsplit(" b/", 1)[-1]
            if NOT_DATA_PATHS.search(current):
                current = None
            elif DATA_CHANGE_PATHS.search(current):
                found.append(current)
                current = None
        elif current and line[:1] in "+-" and not line.startswith(("+++", "---")) and DATA_CHANGE_LINES.search(line):
            found.append(current)
            current = None
    return found


def _git(worktree: Path, *arguments: str) -> Optional[str]:
    try:
        done = subprocess.run(["git", "-C", str(worktree), *arguments], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None
