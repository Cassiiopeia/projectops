"""Sessions the watcher started on its own: counted for the daily cap, and forgotten when one came up on another account

successor_starts.json in PROJECTOPS_HOME: {starts: [{at, agent_id, agent_name, alias, run}], bad: {agent_name: {at, real}}}
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from . import store
from .projectops_paths import projectops_home

FILE_NAME = "successor_starts.json"
KEPT_SECONDS = 24 * 60 * 60


def _path() -> Path:
    return projectops_home() / FILE_NAME


def _read() -> dict:
    """Entries of the last day only"""
    state = store.read_json(_path(), {})
    since = time.time() - KEPT_SECONDS
    return {"starts": [item for item in state.get("starts", []) if item["at"] > since],
            "bad": {name: item for name, item in state.get("bad", {}).items() if item["at"] > since}}


def _change(change) -> None:
    _path().parent.mkdir(parents=True, exist_ok=True)
    with store.locked(_path()):
        state = _read()
        change(state)
        store.write_json(_path(), state)


def add(run: Path, agent_id: str, agent_name: str, alias: str) -> None:
    entry = {"at": time.time(), "agent_id": agent_id, "agent_name": agent_name, "alias": alias, "run": run.name}
    _change(lambda state: state["starts"].append(entry))


def count() -> int:
    return len(_read()["starts"])


def started(agent_id: Optional[str]) -> Optional[dict]:
    return next((item for item in _read()["starts"] if item["agent_id"] == agent_id), None)


def is_bad(agent_name: str) -> bool:
    return agent_name in _read()["bad"]


def forget_wrong(agent_id: Optional[str], real_alias: str) -> Optional[dict]:
    """The session runs on another account than it was started for: not counted, its provider is not picked for a day"""
    found = next((item for item in _read()["starts"] if item["agent_id"] == agent_id), None)
    if found is None:
        return None

    def change(state: dict) -> None:
        state["starts"] = [item for item in state["starts"] if item["agent_id"] != agent_id]
        state["bad"][found["agent_name"]] = {"at": time.time(), "real": real_alias}

    _change(change)
    return found
