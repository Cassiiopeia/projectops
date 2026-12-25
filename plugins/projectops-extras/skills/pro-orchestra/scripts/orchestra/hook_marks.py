"""Which sessions the plugin hooks have been seen in. Codex runs them only after the user trusts them (/hooks),
so lead take can tell a Codex lead that they are not on. Standard library only; the hook writes, lead take reads
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import store

FOLDER_NAME = "hook_seen"


def _path(session_id: str) -> Path:
    file_name = re.sub(r"[^A-Za-z0-9_-]", "_", session_id)
    return store.work_dir(store.SKILL_FOLDER_NAME, should_migrate=False) / FOLDER_NAME / file_name


def note(session_id: str) -> None:
    path = _path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def is_seen(session_id: Optional[str]) -> bool:
    return bool(session_id) and _path(session_id).is_file()
