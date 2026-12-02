"""Installed GitHub Actions workflows: file list, display name, trigger events and branch filters.

Line-based reading of the `on:` block (no yaml dependency). Covers `on: push`, `on: [push, ...]` and the
mapping form with inline (`[a, "b"]`) or block (`- a`) branch lists. Anything it cannot read counts as "no filter".
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

WORKFLOWS_RELATIVE_DIR = Path(".github") / "workflows"

_ON_LINE = re.compile(r"""^["']?(on|true)["']?\s*:\s*(.*)$""")
_KEY_LINE = re.compile(r"^(\s+)([A-Za-z_-]+)\s*:\s*(.*)$")
_LIST_ITEM = re.compile(r"""^(\s+)-\s*["']?([^"'#\s]+)["']?""")
_NAME_LINE = re.compile(r"""^name\s*:\s*["']?([^"'#\n]+?)["']?\s*(?:#.*)?$""", re.MULTILINE)
# Filter keys under an event that hold branch names (tags only = never runs on a branch push)
_BRANCH_FILTER_KEYS = ("branches", "branches-ignore")


def list_workflow_files(project_root: Path) -> list[Path]:
    """.github/workflows/*.yml|yaml sorted by name (empty list when the folder is missing)"""
    folder = project_root / WORKFLOWS_RELATIVE_DIR
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and path.suffix in (".yml", ".yaml"))


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def strip_comment_lines(text: str) -> str:
    """Drop whole-line comments and trailing ` # ...` comments (example triggers in headers are not real)"""
    kept = []
    for line in text.splitlines():
        if re.match(r"^\s*#", line):
            continue
        kept.append(re.sub(r"\s+#.*$", "", line))
    return "\n".join(kept)


def read_workflow_name(text: str) -> str | None:
    match = _NAME_LINE.search(text)
    return match.group(1).strip() if match else None


def _parse_inline_list(value: str) -> list[str]:
    """'[main, "deploy"]' > ["main", "deploy"]"""
    inner = value.strip().strip("[]")
    return [item.strip().strip("\"'") for item in inner.split(",") if item.strip()]


def read_triggers(text: str) -> dict[str, dict]:
    """Workflow text > {event: {"branches": list|None, "branches-ignore": list|None, "has_tags": bool}}

    branches None = no branch filter (every branch)
    """
    lines = strip_comment_lines(text).splitlines()
    for index, line in enumerate(lines):
        match = _ON_LINE.match(line)
        if not match:
            continue
        inline = match.group(2).strip()
        if inline:
            events = _parse_inline_list(inline) if inline.startswith("[") else [inline]
            return {event: {"branches": None, "branches-ignore": None, "has_tags": False} for event in events}
        return _read_event_block(lines[index + 1:])
    return {}


def _read_event_block(lines: list[str]) -> dict[str, dict]:
    events: dict[str, dict] = {}
    event_indent = None
    current = None
    filter_key, filter_indent = None, None
    for line in lines:
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            break
        indent = len(line) - len(line.lstrip())
        if event_indent is None:
            event_indent = indent
        if indent == event_indent:
            key_match = _KEY_LINE.match(line)
            if not key_match:
                continue
            current = {"branches": None, "branches-ignore": None, "has_tags": False}
            events[key_match.group(2)] = current
            filter_key = None
            continue
        if current is None:
            continue
        item = _LIST_ITEM.match(line)
        if item and filter_key and indent > filter_indent:
            current[filter_key].append(item.group(2))
            continue
        key_match = _KEY_LINE.match(line)
        if not key_match:
            continue
        key, value = key_match.group(2), key_match.group(3).strip()
        filter_key = None
        if key in ("tags", "tags-ignore"):
            current["has_tags"] = True
        elif key in _BRANCH_FILTER_KEYS:
            if value:
                current[key] = _parse_inline_list(value)
            else:
                current[key] = []
                filter_key, filter_indent = key, len(key_match.group(1))
    return events


def runs_on_push_to(triggers: dict[str, dict], branch: str) -> bool:
    """Whether a push to this branch starts the workflow (GitHub glob patterns approximated with fnmatch)"""
    push = triggers.get("push")
    if push is None:
        return False
    branches, ignored = push.get("branches"), push.get("branches-ignore")
    if branches is None and push.get("has_tags") and ignored is None:
        return False
    if ignored and any(fnmatch.fnmatchcase(branch, pattern) for pattern in ignored):
        return False
    if branches is None:
        return True
    return any(fnmatch.fnmatchcase(branch, pattern) for pattern in branches)
