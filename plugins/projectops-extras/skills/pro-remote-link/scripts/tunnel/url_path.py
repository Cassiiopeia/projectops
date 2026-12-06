"""--path value > URL path: restores a Git Bash (MSYS) converted path, adds the leading slash, rejects what a URL cannot hold"""
from __future__ import annotations

import argparse
import os
import re
import shutil
from pathlib import PureWindowsPath

# MSYS turns /web-index.html into C:/Program Files/Git/web-index.html before Python sees it
_WINDOWS_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")
# Folders under the Git install root that hold bash/sh
_MSYS_BIN_SUFFIXES = (("usr", "bin"), ("bin",))
WINDOWS_HINT = ("pass the page without the leading slash (--path web-index.html) "
                "or prefix the command with MSYS_NO_PATHCONV=1")


def url_path(raw: str) -> str:
    """argparse type for --path: page path with one leading slash (ArgumentTypeError > bad_args with usage)"""
    path = raw.strip()
    if _WINDOWS_DRIVE_PATH.match(path):
        restored = _restore_msys_path(path)
        if restored is None:
            raise argparse.ArgumentTypeError(f"'{raw}' looks like a Windows file path, not a page path; {WINDOWS_HINT}")
        path = restored
    if not path.startswith("/"):
        path = "/" + path
    if any(character.isspace() or ord(character) < 32 for character in path):
        raise argparse.ArgumentTypeError(f"'{raw}' has spaces or control characters; a page path cannot hold them")
    return path


def _restore_msys_path(converted: str):
    """C:/Program Files/Git/web-index.html > /web-index.html when it starts with the MSYS root, else None"""
    normalized = str(PureWindowsPath(converted)).lower()
    for root in _msys_roots():
        prefix = str(PureWindowsPath(root)).lower().rstrip("\\") + "\\"
        if normalized.startswith(prefix):
            return "/" + str(PureWindowsPath(converted))[len(prefix):].replace("\\", "/")
    return None


def _msys_roots() -> list:
    """Git install root candidates: EXEPATH (set by Git Bash) and the folder above bash/sh's bin"""
    roots = []
    exe_path = os.environ.get("EXEPATH")
    if exe_path:
        roots.extend([exe_path, str(PureWindowsPath(exe_path).parent)])
    for shell_name in ("bash", "sh"):
        shell_path = shutil.which(shell_name)
        if not shell_path:
            continue
        folder = PureWindowsPath(shell_path).parent
        for suffix in _MSYS_BIN_SUFFIXES:
            if tuple(part.lower() for part in folder.parts[-len(suffix):]) == suffix:
                roots.append(str(PureWindowsPath(*folder.parts[:-len(suffix)])))
    return roots
