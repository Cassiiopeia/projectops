"""Read and write one setting in config.json. Unknown keys are kept; a broken file is never overwritten."""
from __future__ import annotations

from typing import Any, Optional

from common import config
from common.preferences import _find_repo
from common.settings_table import Setting, describe_choices, is_valid


def _read_path(node: Any, path: str) -> tuple[bool, Any]:
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def current_value(setting: Setting, data: dict, owner: Optional[str], repo: Optional[str]) -> tuple[Any, str]:
    """(value, source): this repository > global > default. An invalid stored value counts as unset"""
    entry = _find_repo(data, owner, repo)
    for source, node, path in (("this repo", entry, setting.repo_path), ("global", data, setting.key)):
        if node and path:
            found, value = _read_path(node, path)
            if found and is_valid(setting, value):
                return value, source
    return setting.default, "default"


def show_rows(settings: tuple, data: dict, owner: Optional[str], repo: Optional[str]) -> list[dict]:
    rows = []
    for setting in settings:
        value, source = current_value(setting, data, owner, repo)
        rows.append({"key": setting.key, "value": value, "source": source, "choices": describe_choices(setting),
                     "default": setting.default, "what": setting.what, "per_repo": bool(setting.repo_path)})
    return rows


def as_table(rows: list[dict]) -> str:
    """Markdown table an agent shows to the person as it is"""
    def cell(value: Any) -> str:
        if value is None:
            return "-"
        if isinstance(value, bool):
            return "on" if value else "off"
        return (", ".join(value) if isinstance(value, list) else str(value)).replace("|", "\\|")

    lines = ["| Setting | Now | From | Can be | What it changes |", "|---|---|---|---|---|"]
    lines += [f"| `{row['key']}` | {cell(row['value'])} | {row['source']} | {cell(row['choices'])} | {row['what']} |"
              for row in rows]
    return "\n".join(lines)


def write_value(setting: Setting, value: Any, owner: Optional[str], repo: Optional[str], *, is_removal: bool = False) -> str:
    """Set or remove one key and return where it was written. Raises ValueError without touching the file"""
    data, status = config.load_with_status()
    if status == "unreadable" or (data is not None and not isinstance(data, dict)):
        raise ValueError("config.json is not readable JSON; fix it first, nothing was changed")
    data = data or {}
    if owner:
        if not setting.repo_path:
            raise ValueError(f"{setting.key} is a global setting; run it without --repo")
        repos = data.setdefault("github", {}).setdefault("repos", [])
        node = _find_repo(data, owner, repo)
        if node is None:
            node = {"owner": owner, "repo": repo}
            repos.append(node)
        path, where = setting.repo_path, f"{owner}/{repo}"
    else:
        node, path, where = data, setting.key, "global"
    *parents, leaf = path.split(".")
    for part in parents:
        child = node.get(part)
        if not isinstance(child, dict):
            if is_removal:
                return where
            child = node[part] = {}
        node = child
    if is_removal:
        node.pop(leaf, None)
    else:
        node[leaf] = value
    config.save(data)
    return where
