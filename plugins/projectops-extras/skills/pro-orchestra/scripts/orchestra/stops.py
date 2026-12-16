"""Is a run, a task or one agent stopped: stop.json of the run, {"run": {...}|null, "tasks": [...], "agents": [...]}
Read by whatever must not wake or continue a stopped worker
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from . import store
from .leases import now_text

STOP_FILE_NAME = "stop.json"


def read(run: Path) -> dict:
    """{run, tasks, agents} as saved; an empty flag set when nothing was stopped"""
    path = Path(run) / STOP_FILE_NAME
    saved = store.read_json_locked(path, {}) if path.is_file() else {}
    return {"run": saved.get("run"), "tasks": list(saved.get("tasks") or []), "agents": list(saved.get("agents") or [])}


def is_stopped(run: Path, task_id: Optional[str] = None, agent_id: Optional[str] = None) -> bool:
    """The whole run is stopped, or the named task or agent is"""
    saved = read(run)
    if saved["run"]:
        return True
    return task_id in saved["tasks"] or agent_id in saved["agents"]


def raise_flag(run: Path, task_ids: Iterable, agent_ids: Iterable, is_whole_run: bool) -> None:
    def add(saved: dict) -> None:
        saved["tasks"] = sorted({*saved["tasks"], *task_ids})
        saved["agents"] = sorted({*saved["agents"], *agent_ids})
        saved["run"] = saved["run"] or ({"at": now_text()} if is_whole_run else None)

    _change(run, add)


def lower_flag(run: Path, task_ids: Iterable, agent_ids: Iterable, is_whole_run: bool) -> None:
    """A whole-run resume clears everything; a narrower one only its own ids (a run-wide stop stays)"""
    def remove(saved: dict) -> None:
        if is_whole_run:
            saved.update(run=None, tasks=[], agents=[])
            return
        saved["tasks"] = [task_id for task_id in saved["tasks"] if task_id not in set(task_ids)]
        saved["agents"] = [agent_id for agent_id in saved["agents"] if agent_id not in set(agent_ids)]

    _change(run, remove)


def _change(run: Path, change) -> None:
    path = Path(run) / STOP_FILE_NAME
    with store.locked(path):
        saved = store.read_json(path, {})
        saved = {"run": saved.get("run"), "tasks": list(saved.get("tasks") or []), "agents": list(saved.get("agents") or [])}
        change(saved)
        store.write_json(path, saved)
