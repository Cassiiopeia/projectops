"""Project identity: repo key (owner-repo, else folder name), repo root, version.yml location"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

VERSION_YML_NAME = "version.yml"
GIT_FOLDER_NAME = ".git"
# Seconds to wait for git before treating the repo as having no origin
GIT_TIMEOUT_SECONDS = 5
# Last two path segments of a remote: https://host/A/B.git, git@host:A/B.git, ssh://git@host/A/B
REMOTE_OWNER_REPO_PATTERN = re.compile(r"[:/]([^:/\s]+)/([^/\s]+?)(?:\.git)?/?$")
# Characters that cannot go into a folder name on Windows or macOS, plus whitespace
UNSAFE_KEY_CHARACTERS = re.compile(r'[\\/:*?"<>|\s\x00-\x1f]+')
FALLBACK_KEY = "project"


@dataclass(frozen=True)
class ProjectInfo:
    key: str
    root: Path
    version_yml: Optional[Path]


def detect(cwd: Path) -> ProjectInfo:
    """Working folder > repo root (the main worktree's folder inside a linked worktree) > key from the origin URL
    (else the root folder name) + version.yml if present
    """
    root = _main_worktree_root(_find_repo_root(Path(cwd).resolve()))
    remote_url = origin_url(root)
    key = _key_from_remote(remote_url) if remote_url else None
    version_yml = root / VERSION_YML_NAME
    return ProjectInfo(
        key=key or _safe_key(root.name),
        root=root,
        version_yml=version_yml if version_yml.is_file() else None,
    )


def is_inside_repo(folder: Path) -> bool:
    """The folder or one of its parents holds .git"""
    root = _find_repo_root(Path(folder).resolve())
    return (root / GIT_FOLDER_NAME).exists()


def _find_repo_root(start: Path) -> Path:
    """Nearest parent holding .git (a folder, or a file in a linked worktree); the start folder if none"""
    for folder in (start, *start.parents):
        if (folder / GIT_FOLDER_NAME).exists():
            return folder
    return start


def _main_worktree_root(root: Path) -> Path:
    """A linked worktree (.git is a file) > the main worktree's folder from git rev-parse --git-common-dir
    Any other folder, a bare common dir or a git failure keeps root
    """
    if not (root / ".git").is_file():
        return root
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(root), capture_output=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return root
    common_dir_text = completed.stdout.strip() if completed.returncode == 0 else ""
    if not common_dir_text:
        return root
    # Relative output is relative to the folder git ran in
    common_dir = (root / common_dir_text).resolve()
    return common_dir.parent if common_dir.name == GIT_FOLDER_NAME and common_dir.parent.is_dir() else root


def origin_url(root: Path) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["git", "config", "--get", "remote.origin.url"],
            cwd=str(root), capture_output=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    url = completed.stdout.strip() if completed.returncode == 0 else ""
    return url or None


def _key_from_remote(remote_url: str) -> Optional[str]:
    matched = REMOTE_OWNER_REPO_PATTERN.search(remote_url.strip())
    if not matched:
        return None
    return _safe_key(f"{matched.group(1)}-{matched.group(2)}")


def _safe_key(text: str) -> str:
    """Folder-name safe key: unsafe characters and whitespace > "-", no leading/trailing dots or dashes (Windows)"""
    cleaned = UNSAFE_KEY_CHARACTERS.sub("-", text).strip(".-")
    return cleaned or FALLBACK_KEY
