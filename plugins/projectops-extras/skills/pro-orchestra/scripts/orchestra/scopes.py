"""Task scopes: which files a task touches (repo-relative paths) and whether two scopes share files"""
from __future__ import annotations

import posixpath
import re
from typing import Sequence

# Scope entries stay inside the repo: a drive letter (C:\x) marks an absolute path like a leading slash does
DRIVE_LETTER_PATTERN = re.compile(r"^[A-Za-z]:")


def is_valid_scope(scope) -> bool:
    """A non-empty list of repo-relative paths: no blank entry, no absolute path, no '..' step"""
    is_list_of_text = isinstance(scope, (list, tuple)) and all(isinstance(entry, str) for entry in scope)
    return is_list_of_text and bool(scope) and all(_is_repo_relative_path(entry) for entry in scope)


def scopes_overlap(first_scope: Sequence[str], second_scope: Sequence[str]) -> bool:
    """Two scopes share files when one entry is a path prefix of the other (whole folders, separators normalized)"""
    first_paths = [_path_parts(entry) for entry in first_scope if isinstance(entry, str)]
    second_paths = [_path_parts(entry) for entry in second_scope if isinstance(entry, str)]
    return any(_is_prefix_either_way(first, second) for first in first_paths for second in second_paths)


def _is_repo_relative_path(entry: str) -> bool:
    normalized = entry.replace("\\", "/").strip()
    if not normalized or normalized.startswith("/") or DRIVE_LETTER_PATTERN.match(normalized):
        return False
    return ".." not in normalized.split("/")


def _path_parts(scope_entry: str) -> tuple:
    """lib\\a/ > ("lib", "a"); "." > () (the whole repo)"""
    normalized = posixpath.normpath(scope_entry.replace("\\", "/").strip())
    return tuple(part for part in normalized.split("/") if part and part != ".")


def _is_prefix_either_way(first: tuple, second: tuple) -> bool:
    shorter, longer = (first, second) if len(first) <= len(second) else (second, first)
    return longer[:len(shorter)] == shorter
