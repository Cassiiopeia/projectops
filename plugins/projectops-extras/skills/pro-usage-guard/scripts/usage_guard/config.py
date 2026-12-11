"""Settings: the usage-guard section of ~/.projectops/config/config.json
Read: the whole file, this key only. Write: re-read the whole file, replace this key, write atomically (other keys and PATs kept).
Never stored here: tokens, emails, usage values.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .projectops_paths import config_file

SECTION_KEY = "usage-guard"
# Optional override for tests and trials (path to a config.json)
CONFIG_PATH_ENV = "PRO_USAGE_GUARD_CONFIG"
DEFAULT_ON_UNKNOWN = "stop"
ON_UNKNOWN_CHOICES = ("stop", "go")
DEFAULT_RESET_SOON_MINUTES = 30
# Endpoint trouble (429, 5xx, network) with no recent reading: go by default, the limits are not known to be hit
DEFAULT_ON_LOOKUP_ERROR = "go"
# How long a hook waits for the check before treating it as a lookup error; the max stays under the hooks.json timeout
DEFAULT_CHECK_TIMEOUT_SECONDS = 10
MAX_CHECK_TIMEOUT_SECONDS = 15
# Burn rate (percent points per hour) assumed when fewer than two readings exist in the current reset period
DEFAULT_ESTIMATE_RATE_FIVE_HOUR = 25
DEFAULT_ESTIMATE_RATE_WEEKLY = 3
PRIVATE_FILE_MODE = 0o600
DEFAULT_HANDOFF_PREFIX = "[handoff]"


class ConfigError(Exception):
    """config.json exists but cannot be read as a JSON object (never overwritten in that state)"""


def config_path() -> Path:
    override = os.environ.get(CONFIG_PATH_ENV)
    return Path(override).expanduser() if override else config_file()


def _read_whole(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigError(f"{path}: {type(error).__name__}") from error
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top level is not an object")
    return data


def load_section(path: Path | None = None) -> dict:
    data = _read_whole(path or config_path())
    section = data.get(SECTION_KEY)
    return section if isinstance(section, dict) else {}


def save_section(section: dict, path: Path | None = None) -> Path:
    """Replace only the usage-guard key; empty values are dropped and an empty section removes the key"""
    path = path or config_path()
    section = {key: value for key, value in section.items() if value not in (None, [], {})}
    data = _read_whole(path)
    if section:
        data[SECTION_KEY] = section
    else:
        data.pop(SECTION_KEY, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Keep the existing mode (config.json holds PATs), new files are private
    os.chmod(temporary, (path.stat().st_mode & 0o777) if path.exists() else PRIVATE_FILE_MODE)
    os.replace(temporary, path)
    return path


# Typed getters with defaults

def on_unknown(section: dict) -> str:
    value = section.get("on_unknown")
    return value if value in ON_UNKNOWN_CHOICES else DEFAULT_ON_UNKNOWN


def on_lookup_error(section: dict) -> str:
    value = section.get("on_lookup_error")
    return value if value in ON_UNKNOWN_CHOICES else DEFAULT_ON_LOOKUP_ERROR


def check_timeout_seconds(section: dict) -> int:
    value = section.get("check_timeout_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 1:
        return DEFAULT_CHECK_TIMEOUT_SECONDS
    return min(int(value), MAX_CHECK_TIMEOUT_SECONDS)


def estimate_rates(section: dict) -> dict[str, float]:
    """{"five_hour", "long"} default burn rates for estimates (long = weekly and every other window)"""
    def number(key: str, default: float) -> float:
        value = section.get(key)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else default
    return {"five_hour": number("estimate_rate_five_hour", DEFAULT_ESTIMATE_RATE_FIVE_HOUR),
            "long": number("estimate_rate_weekly", DEFAULT_ESTIMATE_RATE_WEEKLY)}


def reset_soon_minutes(section: dict) -> int:
    value = section.get("reset_soon_minutes")
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else DEFAULT_RESET_SOON_MINUTES


def reset_soon_by_window(section: dict) -> dict[str, int]:
    """{window: minutes} overrides of reset_soon_minutes; a window not listed uses reset_soon_minutes"""
    raw = section.get("reset_soon_minutes_by_window")
    if not isinstance(raw, dict):
        return {}
    return {str(window).strip().lower(): int(minutes) for window, minutes in raw.items()
            if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) and minutes >= 0}


def timezone_of(section: dict) -> tuple[tzinfo, str]:
    """(zone, name) from settings; unset or unknown zone > this computer's local zone"""
    name = section.get("timezone")
    if isinstance(name, str) and name.strip():
        try:
            return ZoneInfo(name.strip()), name.strip()
        except (ZoneInfoNotFoundError, ValueError):
            pass
    system_name = _system_zone_name()
    if system_name:
        try:
            return ZoneInfo(system_name), system_name
        except (ZoneInfoNotFoundError, ValueError):
            pass
    local = datetime.now().astimezone().tzinfo
    return local, str(local)


def _system_zone_name() -> str | None:
    """IANA name of this computer's zone from TZ or the /etc/localtime link (macOS, Linux)"""
    if os.environ.get("TZ"):
        return os.environ["TZ"].lstrip(":")
    try:
        target = os.readlink("/etc/localtime")
    except OSError:
        return None
    marker = "zoneinfo/"
    return target.split(marker, 1)[1] if marker in target else None


def enforce_hook(section: dict) -> bool:
    """PreToolUse dispatch guard on (default off; the hook reads this key itself, see hooks/usage_guard_hook.py)"""
    return section.get("enforce_hook") is True



def enforce_prompt_hook(section: dict) -> bool:
    """Prompt-level enforcement (UserPromptSubmit / omp before_agent_start); off by default"""
    return section.get("enforce_prompt_hook") is True


def handoff_prefix(section: dict) -> str:
    """Prompt prefix that grants one wrap-up turn when blocked only by usage cap/pace"""
    value = section.get("handoff_prefix")
    return value.strip() if isinstance(value, str) and value.strip() else DEFAULT_HANDOFF_PREFIX

def ask_on_orchestration(section: dict) -> bool:
    """Ask once per conversation before orchestration whether to apply the rules (default on)"""
    return section.get("ask_on_orchestration") is not False


def saved_profiles(section: dict) -> list[dict]:
    return [entry for entry in section.get("profiles", []) if isinstance(entry, dict) and entry.get("alias")]


def extra_paths(section: dict) -> dict[str, list[str]]:
    raw = section.get("extra_paths")
    if not isinstance(raw, dict):
        return {}
    return {provider: [str(path) for path in paths if isinstance(path, str)]
            for provider, paths in raw.items() if isinstance(paths, list)}


def agent_map(section: dict) -> dict[str, dict[str, str]]:
    raw = section.get("agent_map")
    if not isinstance(raw, dict):
        return {}
    return {tool: {str(name): str(alias) for name, alias in names.items()}
            for tool, names in raw.items() if isinstance(names, dict)}


def rules(section: dict) -> list[dict]:
    return [rule for rule in section.get("rules", []) if isinstance(rule, dict)]


def model_rules(section: dict) -> list[dict]:
    raw = section.get("model_rules")
    return [rule for rule in raw if isinstance(rule, dict)] if isinstance(raw, list) else []


def language(cli_value: str | None) -> str:
    """--lang > preferences.language in config.json > LC_ALL / LANG > macOS AppleLocale > en"""
    if cli_value:
        return "ko" if cli_value.lower().startswith("ko") else "en"
    try:
        preferences = _read_whole(config_path()).get("preferences")
    except ConfigError:
        preferences = None
    configured = preferences.get("language") if isinstance(preferences, dict) else None
    if isinstance(configured, str) and configured:
        return "ko" if configured.lower().startswith("ko") else "en"
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "")
        if value and not value.startswith(("C", "POSIX", "en")):
            return "ko" if value.lower().startswith("ko") else "en"
    return "ko" if _apple_locale().lower().startswith("ko") else "en"


def _apple_locale() -> str:
    if sys.platform != "darwin":
        return ""
    try:
        completed = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (completed.stdout or "").strip() if completed.returncode == 0 else ""
