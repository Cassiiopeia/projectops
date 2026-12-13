"""Files pro-linkedin keeps outside the repo: settings (config.json `linkedin` section), local records and the lock"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from linkedin_ops import projectops_paths

SKILL_FOLDER = "linkedin"
CONFIG_SECTION = "linkedin"
# key > (default, lowest, highest); pacing limits are clamped so they cannot be switched off
NUMBER_SETTINGS = {"min_gap_seconds": (120, 60, 3600), "daily_limit": (10, 1, 25)}
TEXT_SETTINGS = {"browser_profile": "linkedin"}
BOOL_SETTINGS = {"headed": True, "audience": False}
LOCK_STALE_SECONDS = 600


class SettingError(ValueError):
    pass


def work_folder() -> Path:
    folder = projectops_paths.work_dir(SKILL_FOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _read_config() -> dict:
    """An unreadable config raises: writing over it would drop other skills' settings and tokens"""
    try:
        data = read_json(projectops_paths.config_file(), {})
    except (ValueError, OSError) as error:
        raise SettingError(f"config.json cannot be read: {error}") from error
    if not isinstance(data, dict):
        raise SettingError("config.json is not a JSON object")
    return data


def settings() -> dict:
    section = _read_config().get(CONFIG_SECTION)
    section = section if isinstance(section, dict) else {}
    values = {}
    for key, (default, low, high) in NUMBER_SETTINGS.items():
        raw = section.get(key, default)
        values[key] = min(high, max(low, raw)) if isinstance(raw, int) and not isinstance(raw, bool) else default
    for key, default in TEXT_SETTINGS.items():
        values[key] = section.get(key) if isinstance(section.get(key), str) and section.get(key) else default
    for key, default in BOOL_SETTINGS.items():
        values[key] = section.get(key) if isinstance(section.get(key), bool) else default
    return values


def parse_setting(key: str, raw: str):
    if key in NUMBER_SETTINGS:
        _, low, high = NUMBER_SETTINGS[key]
        if not raw.isdigit() or not low <= int(raw) <= high:
            raise SettingError(f"{key} must be a whole number from {low} to {high}")
        return int(raw)
    if key in BOOL_SETTINGS:
        words = {"true": True, "on": True, "false": False, "off": False}
        if raw.lower() not in words:
            raise SettingError(f"{key} must be on or off")
        return words[raw.lower()]
    if key in TEXT_SETTINGS:
        if not raw.replace("-", "").replace("_", "").isalnum():
            raise SettingError(f"{key} takes letters, digits, - and _")
        return raw
    known = sorted([*NUMBER_SETTINGS, *TEXT_SETTINGS, *BOOL_SETTINGS])
    raise SettingError(f"unknown setting {key!r}; known: {', '.join(known)}")


def change_setting(key: str, raw: str | None) -> dict:
    """Set (raw) or remove (None) one key of the linkedin section; every other section is kept"""
    data = _read_config()
    section = data.get(CONFIG_SECTION)
    section = dict(section) if isinstance(section, dict) else {}
    if raw is None:
        section.pop(key, None)
    else:
        section[key] = parse_setting(key, raw)
    data[CONFIG_SECTION] = section
    write_json(projectops_paths.config_file(), data)
    return settings()


@contextmanager
def single_action_lock():
    """One browser action at a time on this computer. Raises BusyError while another one runs"""
    path = work_folder() / "action.lock"
    try:
        if time.time() - path.stat().st_mtime > LOCK_STALE_SECONDS:
            path.unlink()
    except FileNotFoundError:
        pass
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as error:
        raise BusyError("another pro-linkedin action is running") from error
    try:
        os.close(descriptor)
        yield
    finally:
        path.unlink(missing_ok=True)


class BusyError(RuntimeError):
    pass
