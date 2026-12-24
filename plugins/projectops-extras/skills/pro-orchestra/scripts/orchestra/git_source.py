"""What another machine can get through git: the clone address without credentials, a commit that is on the remote, a branch it may push"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional, Union

from . import project
from .refusal import Refusal

GIT_TIMEOUT_SECONDS = 15
# The remote whose address the workers clone
CLONED_REMOTE = "origin"
# https://user:token@host/... > https://host/... (an ssh address carries only a login name and stays as it is)
URL_CREDENTIALS_PATTERN = re.compile(r"^(https?://)[^/@]*@", re.IGNORECASE)
# Never pushed to by a worker, whatever the remote calls its default branch
PROTECTED_BRANCHES = ("main", "master")
REVISION_MAX_CHARACTERS = 200


def clone_url(root: Path) -> Union[str, Refusal]:
    url = project.origin_url(root)
    return URL_CREDENTIALS_PATTERN.sub(r"\1", url) if url else Refusal("no_git_remote", {"root": str(root)})


def repository_of(folder: Path) -> Union[Path, Refusal]:
    """The top folder of the git repository that holds folder"""
    top = _git(folder, "rev-parse", "--show-toplevel") if folder.is_dir() else None
    return Path(top) if top else Refusal("repo_not_git", {"repo": str(folder)})


def pushed_commit(folder: Path, revision: str) -> Union[str, Refusal]:
    """Full id of the revision, when a branch of the cloned remote contains it: another machine gets nothing else"""
    details = {"revision": revision[:REVISION_MAX_CHARACTERS], "folder": str(folder)}
    if revision.startswith("-"):
        return Refusal("unknown_commit", details)
    commit = _git(folder, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
    if not commit:
        return Refusal("unknown_commit", details)
    if not _git(folder, "branch", "--remotes", "--list", f"{CLONED_REMOTE}/*", "--contains", commit):
        return Refusal("commit_not_pushed", {**details, "commit": commit})
    return commit


def has_uncommitted_changes(folder: Path) -> bool:
    return bool(_git(folder, "status", "--porcelain", "--untracked-files=no"))


def branch_refusal(folder: Path, branch: str) -> Optional[Refusal]:
    """A usable branch name that is not the default branch"""
    if branch.startswith("-") or "@{" in branch or not _git(folder, "check-ref-format", "--branch", branch):
        return Refusal("bad_branch", {"branch": branch[:REVISION_MAX_CHARACTERS]})
    default_branch = (_git(folder, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").partition("/")[2]
    if branch in (*PROTECTED_BRANCHES, default_branch):
        return Refusal("protected_branch", {"branch": branch})
    return None


def _git(folder: Path, *arguments: str) -> Optional[str]:
    """Output of a read-only git command, None when it failed"""
    try:
        completed = subprocess.run(["git", *arguments], cwd=str(folder), capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=GIT_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None
