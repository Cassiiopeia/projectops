"""Claude Code profiles on this machine: default (CLAUDE_CONFIG_DIR unset) and each ~/.claude-* folder (#1286)
Original in pro-brain; scripts/sync_extras.py copies it into pro-gbrain (standard library only, no relative imports)
"""
from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
DEFAULT_PROFILE_NAME = "default"
DEFAULT_PROFILE_FOLDER = ".claude"
# Extra profiles: ~/.claude-b, ~/.claude-work, ... (folders only; ~/.claude.json* backups are files)
EXTRA_PROFILE_PATTERN = ".claude-*"
USER_CONFIG_FILE = ".claude.json"
SETTINGS_FILE = "settings.json"
TRANSCRIPTS_FOLDER = "projects"
# A folder counts as a profile when Claude Code has written one of these into it
PROFILE_MARKERS = (SETTINGS_FILE, USER_CONFIG_FILE, TRANSCRIPTS_FOLDER)
# Hook entries written by `gbrain setup` carry this key
GBRAIN_HOOK_MARKER = "_gbrain"


@dataclass(frozen=True)
class Profile:
    name: str                 # "default" or the folder name (.claude-b)
    config_dir: Path          # folder with settings.json and projects/
    env_value: str | None     # CLAUDE_CONFIG_DIR to run Claude Code or gbrain with (None = unset)

    @property
    def user_config_file(self) -> Path:
        return Path.home() / USER_CONFIG_FILE if self.env_value is None else self.config_dir / USER_CONFIG_FILE

    @property
    def settings_file(self) -> Path:
        return self.config_dir / SETTINGS_FILE

    @property
    def transcripts_folder(self) -> Path:
        return self.config_dir / TRANSCRIPTS_FOLDER


def profile_for_folder(folder: str | Path) -> Profile:
    # ~/.claude is the default profile: CLAUDE_CONFIG_DIR=~/.claude would read ~/.claude/.claude.json, not ~/.claude.json
    path = Path(folder).expanduser().resolve()
    if path == (Path.home() / DEFAULT_PROFILE_FOLDER).resolve():
        return Profile(DEFAULT_PROFILE_NAME, path, None)
    return Profile(path.name, path, str(path))


def current_profile() -> Profile:
    value = os.environ.get(CONFIG_DIR_ENV)
    return profile_for_folder(value) if value else profile_for_folder(Path.home() / DEFAULT_PROFILE_FOLDER)


def _is_profile_folder(path: Path) -> bool:
    return path.is_dir() and any((path / marker).exists() for marker in PROFILE_MARKERS)


def discover_profiles(config_dirs: list[str] | None = None) -> list[Profile]:
    """--config-dir values when given (repeatable), else default + every ~/.claude-* profile + the current one"""
    if config_dirs:
        folders = [Path(folder).expanduser() for folder in config_dirs]
    else:
        home = Path.home()
        folders = [home / DEFAULT_PROFILE_FOLDER, *sorted(home.glob(EXTRA_PROFILE_PATTERN))]
        folders = [folder for folder in folders if _is_profile_folder(folder)]
        folders.append(current_profile().config_dir)
    profiles = []
    for folder in folders:
        profile = profile_for_folder(folder)
        if profile not in profiles:
            profiles.append(profile)
    return profiles


@contextlib.contextmanager
def activated(profile: Profile):
    """Run a block as this profile: CLAUDE_CONFIG_DIR set or removed in os.environ, restored afterwards"""
    previous = os.environ.get(CONFIG_DIR_ENV)
    if profile.env_value is None:
        os.environ.pop(CONFIG_DIR_ENV, None)
    else:
        os.environ[CONFIG_DIR_ENV] = profile.env_value
    try:
        yield profile
    finally:
        if previous is None:
            os.environ.pop(CONFIG_DIR_ENV, None)
        else:
            os.environ[CONFIG_DIR_ENV] = previous


def profile_environment(profile: Profile, base_env: dict) -> dict:
    """Copy of base_env for a subprocess running as this profile"""
    env = dict(base_env)
    if profile.env_value is None:
        env.pop(CONFIG_DIR_ENV, None)
    else:
        env[CONFIG_DIR_ENV] = profile.env_value
    return env


def _read_json(path: Path) -> dict | None:
    # Own copy of common.read_json: this file is copied into two skills and imports nothing from either
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def mcp_servers(profile: Profile) -> dict | None:
    """User-scope MCP entries of the profile (the raw entries, may hold tokens: never print them); None when unreadable"""
    data = _read_json(profile.user_config_file)
    if data is None:
        return None
    servers = data.get("mcpServers")
    return servers if isinstance(servers, dict) else {}


def describe_entry(entry: dict) -> dict:
    """Secret-free view of one MCP entry: transport and the URL without userinfo or query"""
    url = str(entry.get("url") or "")
    if url:
        scheme, _, rest = url.partition("://")
        host_and_path = rest.split("@", 1)[-1].split("?", 1)[0]
        return {"transport": entry.get("type") or "http", "url": f"{scheme}://{host_and_path}"}
    return {"transport": "stdio", "command": Path(str(entry.get("command") or "")).name}


def gbrain_hooks(profile: Profile) -> dict:
    """settings.json hook groups that call gbrain, by event (raw groups)"""
    data = _read_json(profile.settings_file) or {}
    found = {}
    for event, groups in (data.get("hooks") or {}).items():
        for group in groups if isinstance(groups, list) else []:
            commands = [hook.get("command") or "" for hook in (group.get("hooks") or []) if isinstance(hook, dict)]
            if any("gbrain" in command for command in commands):
                found.setdefault(event, []).append(group)
    return found
