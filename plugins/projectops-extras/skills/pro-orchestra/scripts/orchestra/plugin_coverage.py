"""Where the lineage hook can run: is projectops-extras enabled in each Claude Code profile folder
Folders: ~/.claude, ~/.claude-*, $CLAUDE_CONFIG_DIR. Only settings.json enabledPlugins is read, loosely: anything unreadable is "unknown"
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

PLUGIN_NAME = "projectops-extras"
STATE_ENABLED = "enabled"
STATE_DISABLED = "disabled"
# settings.json lists plugins but not this one (the repo's own settings may still enable it)
STATE_NOT_LISTED = "not_listed"
STATE_UNKNOWN = "unknown"
# States in which the hook is known not to run from this profile's own settings
STATES_WITHOUT_COVERAGE = (STATE_DISABLED, STATE_NOT_LISTED)

DEFAULT_FOLDER_NAME = ".claude"
EXTRA_FOLDER_PATTERN = ".claude-*"
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
SETTINGS_FILE_NAME = "settings.json"
ENABLED_PLUGINS_KEY = "enabledPlugins"
# A folder is a profile when it holds one of these (usage-guard uses the same markers)
PROFILE_MARKERS = (SETTINGS_FILE_NAME, ".claude.json", "projects", ".credentials.json")
# A settings file larger than this is not read (it is a few hundred bytes in practice)
SETTINGS_MAX_BYTES = 1_000_000
# enabledPlugins keys read <plugin>@<marketplace>
MARKETPLACE_SEPARATOR = "@"


def coverage() -> list:
    """One row per Claude Code profile folder: {folder (shown with ~), state}"""
    try:
        home = Path.home()
        folders = profile_folders(home)
    except (RuntimeError, OSError):  # no home folder can be worked out
        return []
    return [{"folder": _shown_path(folder, home), "state": plugin_state(folder)} for folder in folders]


def profile_folders(home: Path) -> list:
    """~/.claude first, then ~/.claude-* sorted, then $CLAUDE_CONFIG_DIR; only folders that look like a profile"""
    candidates = [home / DEFAULT_FOLDER_NAME, *sorted(home.glob(EXTRA_FOLDER_PATTERN))]
    configured = os.environ.get(CLAUDE_CONFIG_DIR_ENV)
    if configured:
        candidates.append(Path(configured).expanduser())
    unique = list(dict.fromkeys(candidates))
    return [folder for folder in unique if _is_profile_folder(folder)]


def plugin_state(folder: Path) -> str:
    """enabled | disabled | not_listed, or unknown when settings.json or its enabledPlugins cannot be read"""
    enabled_plugins = _enabled_plugins(folder)
    if enabled_plugins is None:
        return STATE_UNKNOWN
    values = [value for key, value in enabled_plugins.items() if str(key).split(MARKETPLACE_SEPARATOR)[0] == PLUGIN_NAME]
    if any(value is True for value in values):
        return STATE_ENABLED
    return STATE_DISABLED if values else STATE_NOT_LISTED


def folders_without_coverage(rows: list) -> list:
    return [row["folder"] for row in rows if row["state"] in STATES_WITHOUT_COVERAGE]


def _enabled_plugins(folder: Path) -> Optional[dict]:
    settings_path = folder / SETTINGS_FILE_NAME
    try:
        if settings_path.stat().st_size > SETTINGS_MAX_BYTES:
            return None
        settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    enabled_plugins = settings.get(ENABLED_PLUGINS_KEY) if isinstance(settings, dict) else None
    return enabled_plugins if isinstance(enabled_plugins, dict) else None


def _is_profile_folder(folder: Path) -> bool:
    try:
        return folder.is_dir() and any((folder / marker).exists() for marker in PROFILE_MARKERS)
    except OSError:
        return False


def _shown_path(folder: Path, home: Path) -> str:
    """~/.claude-b for a folder under home, the full path otherwise"""
    try:
        return "~/" + folder.relative_to(home).as_posix()
    except ValueError:
        return str(folder)
