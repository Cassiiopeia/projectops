"""Other machines this computer may give work to: config.json orchestra.machines, user layer only
An entry holds how to reach the machine and how its workers start. No link, token or password: the runtime keeps the connection
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from typing import Optional

from . import config, runtimes
from .leases import now_text
from .refusal import Refusal
from .runtimes.base import MachineTarget

SECTION_KEY = config.MACHINES_KEY
# This computer: always usable, never an entry
HERE = "here"
# --on all: every saved machine and this computer
ALL = "all"
OS_MACOS, OS_WINDOWS, OS_LINUX = "macos", "windows", "linux"
OS_NAMES = (OS_MACOS, OS_WINDOWS, OS_LINUX)
# Names go into shell lines and task records; here and all have their own meaning
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
RESERVED_NAMES = (HERE, ALL)
NAME_SHOWN_MAX_CHARACTERS = 40
WORKER_KEYS = ("agent", "model", "effort", "mode")
# A worker cannot start without these two
REQUIRED_WORKER_KEYS = ("agent", "model")


@dataclass(frozen=True)
class Machine:
    """One saved machine: runtime and ref reach it, start is the runtime's id of the place a worker session opens in"""
    name: str
    os: Optional[str] = None
    runtime: Optional[str] = None
    ref: Optional[str] = None
    worker: dict = field(default_factory=dict)
    start: Optional[str] = None
    repos: dict = field(default_factory=dict)
    can: tuple = ()
    checked_at: Optional[str] = None

    @property
    def is_ready(self) -> bool:
        """Everything a worker needs to start there is known"""
        return bool(self.runtime and self.ref and (self.start or _finds_start(self.runtime)) and all(self.worker.get(key) for key in REQUIRED_WORKER_KEYS))

    def target(self) -> MachineTarget:
        return MachineTarget(ref=self.ref or "", start=self.start, effort=self.worker.get("effort"), mode=self.worker.get("mode"))

    def to_dict(self) -> dict:
        return {"name": self.name, "os": self.os, "runtime": self.runtime, "ref": self.ref, "worker": dict(self.worker),
                "start": self.start, "repos": dict(self.repos), "can": list(self.can), "checked_at": self.checked_at,
                "is_ready": self.is_ready}


def _finds_start(runtime_name: Optional[str]) -> bool:
    """The machine's runtime looks the start up itself, so a saved start is not needed"""
    runtime = runtimes.get(runtime_name) if runtime_name else None
    return bool(runtime and runtime.finds_machine_start)


def this_os() -> str:
    if sys.platform == "darwin":
        return OS_MACOS
    return OS_WINDOWS if sys.platform.startswith("win") else OS_LINUX


def is_valid_name(name) -> bool:
    return isinstance(name, str) and NAME_PATTERN.fullmatch(name) is not None and name not in RESERVED_NAMES


# Reading

def saved() -> dict:
    """Machine name > Machine, in the order they were added; entries that are not usable objects are left out"""
    section = config.user_settings().get(SECTION_KEY)
    entries = section if isinstance(section, dict) else {}
    return {name: _machine_of(name, entry) for name, entry in entries.items() if is_valid_name(name) and isinstance(entry, dict)}


def find(name: Optional[str]) -> Optional[Machine]:
    return saved().get(name) if name else None


def _machine_of(name: str, entry: dict) -> Machine:
    worker = entry.get("worker") if isinstance(entry.get("worker"), dict) else {}
    repos = entry.get("repos") if isinstance(entry.get("repos"), dict) else {}
    can = entry.get("can") if isinstance(entry.get("can"), list) else []
    return Machine(name=name, os=_text(entry.get("os")), runtime=_text(entry.get("runtime")), ref=_text(entry.get("ref")),
                   worker={key: worker[key] for key in WORKER_KEYS if _text(worker.get(key))}, start=_text(entry.get("start")),
                   repos={key: path for key, path in repos.items() if _text(path)},
                   can=tuple(item for item in can if _text(item)), checked_at=_text(entry.get("checked_at")))


def _text(value) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def unknown_refusal(name) -> Refusal:
    return Refusal("unknown_machine", {"name": str(name)[:NAME_SHOWN_MAX_CHARACTERS], "machines": [HERE, *saved()]})


def live_row(machine: Machine) -> dict:
    """The saved entry plus is_online and problem, read from its runtime now"""
    runtime = runtimes.get(machine.runtime) if machine.runtime else None
    known = runtime.machines() if runtime and runtime.can_reach_machines else "its runtime cannot reach other machines"
    if isinstance(known, str):
        return {**machine.to_dict(), "is_online": False, "problem": known}
    row = next((row for row in known if row["ref"] == machine.ref), None)
    if row is None:
        return {**machine.to_dict(), "is_online": False, "problem": "not registered in the runtime any more"}
    return {**machine.to_dict(), "is_online": row["is_online"], "problem": row["problem"]}


def call_arguments(task: Optional[dict]) -> Optional[dict]:
    """Extra arguments for the runtime's send, status and stop calls: {} for a worker here, {machine_ref} for one elsewhere
    The id kept at dispatch wins: the name may have been removed or given to another machine since
    None when neither is known: a call without the reference would look for the worker on this computer
    """
    name = task.get("machine") if task else None
    if not name:
        return {}
    machine = find(name)
    machine_ref = task.get("machine_ref") or (machine.ref if machine else None)
    return {"machine_ref": machine_ref} if machine_ref else None


# Writing

def save(name: str, patch: dict) -> Machine:
    """Merge patch into the machine's entry (created when new) and stamp the time; empty values of patch are left out"""
    kept = {key: value for key, value in patch.items() if value not in (None, {}, [])}
    config.save_user({SECTION_KEY: {name: {**kept, "checked_at": now_text()}}})
    return saved()[name]


def remove(name: str) -> bool:
    """False when there is no such machine"""
    return config.remove_user_entry(SECTION_KEY, name)
