"""Is a run, a task or one agent stopped: stop.json of the run, {"run": {...}|null, "tasks": [...], "agents": [...]}
Read by whatever must not wake or continue a stopped worker
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import store

STOP_FILE_NAME = "stop.json"


def is_stopped(run: Path, task_id: Optional[str] = None, agent_id: Optional[str] = None) -> bool:
    """The whole run is stopped, or the named task or agent is"""
    path = Path(run) / STOP_FILE_NAME
    saved = store.read_json_locked(path, {}) if path.is_file() else {}
    if saved.get("run"):
        return True
    return task_id in (saved.get("tasks") or []) or agent_id in (saved.get("agents") or [])
