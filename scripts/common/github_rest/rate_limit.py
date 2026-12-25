"""One rate-limit pause shared by every projectops process of this computer (they use the same token)"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Optional

from common.projectops_paths import work_dir

# Longest wait made inside a call; a longer pause is answered at once, with the time to come back
MAX_WAIT_SECONDS = 90
# GitHub asks to wait at least a minute when it refuses without saying how long
DEFAULT_PAUSE_SECONDS = 60
STATE_FILE_NAME = "rate_limit.json"
TOKEN_KEY_LENGTH = 12


def _state_file() -> Path:
    return work_dir("github", should_migrate=False) / STATE_FILE_NAME


def _key_of(token: str) -> str:
    """The token itself is never written"""
    return hashlib.sha256(token.encode()).hexdigest()[:TOKEN_KEY_LENGTH]


def _read() -> dict:
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def pause_seconds_left(token: str) -> int:
    """Seconds this token is still resting; 0 when it is free"""
    until = _read().get(_key_of(token))
    return max(0, int(until - time.time()) + 1) if isinstance(until, (int, float)) and until > time.time() else 0


def note_pause(token: str, seconds: int) -> None:
    """Tell the other processes; a shorter pause never replaces a longer one. Failing to write only loses the hint"""
    state = {key: until for key, until in _read().items() if isinstance(until, (int, float)) and until > time.time()}
    state[_key_of(token)] = max(state.get(_key_of(token), 0), time.time() + seconds)
    try:
        path = _state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        return


def retry_seconds(headers: dict) -> Optional[int]:
    """What GitHub said: retry-after, else the reset time of a used-up quota; None when it said nothing"""
    if headers.get("retry-after", "").isdigit():
        return int(headers["retry-after"])
    if headers.get("x-ratelimit-remaining") == "0" and headers.get("x-ratelimit-reset", "").isdigit():
        return max(0, int(headers["x-ratelimit-reset"]) - int(time.time()))
    return None
