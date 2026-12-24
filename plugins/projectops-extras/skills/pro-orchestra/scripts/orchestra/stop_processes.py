"""Processes of a stopped tree: ended only when proven to belong to it
Proof: the process group of a recorded job (same start time), or an environment that holds a stopped agent's id
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from pathlib import Path

from . import detached, job_object, store
from .runtimes import PROCESS_ID_ENVS as ID_VARIABLES
from .wait_commands import jobs_folder

# Seconds between TERM and KILL
TERMINATE_SECONDS = 5


def running_jobs(run: Path, task_ids: set, agent_ids: set, is_whole_run: bool) -> list:
    """(record path, record) of the run's running jobs inside the stopped scope"""
    found = []
    for path in sorted(jobs_folder(str(run)).glob("*.json")):
        record = store.read_json(path, {})
        if record.get("status") == "running" and (
                is_whole_run or record.get("task_id") in task_ids or record.get("owner_agent_id") in agent_ids):
            found.append((path, record))
    return found


def stop_job(path: Path, record: dict) -> str:
    """Marked stopped first (nobody is woken for it) > its Windows job, else its process tree, only if the pid is
    still the same process > "" when nothing of it is left, else what could not be ended or is not known
    """
    record["status"] = "stopped"
    store.write_json(path, record, 0o600)
    pid, started = record.get("pid"), record.get("pid_started_at")
    if not pid:
        return ""  # not started yet: run_job sees the mark and does not leave it running
    left = job_object.end(record["job_object"]) if record.get("job_object") else None
    if left is not None:
        return describe_left(record, left)
    if not started or detached.process_start(pid) != started:
        return f"job {record['id']}: its shell was already gone, so what it had started could not be checked"
    left = detached.end_tree(pid, started, None if os.name == "nt" else record.get("pgid"))
    return describe_left(record, left) or describe_ungrouped(record)


def describe_ungrouped(record: dict) -> str:
    """On Windows a tree walk cannot find a program whose parent had ended; "" elsewhere, where the group does"""
    if os.name != "nt":
        return ""
    return f"job {record['id']}: its Windows job could not be used, so a program whose parent had already ended may still run"


def describe_left(record: dict, left: list | None) -> str:
    """What end_tree answered, in words; "" when everything ended"""
    if left is None:
        return f"job {record['id']}: the processes could not be listed, so only its shell was ended"
    return f"job {record['id']}: could not end pid {', '.join(map(str, left))}" if left else ""


def pids_of(agent_ids: set) -> list:
    """Processes whose environment names a stopped agent; [] where the OS does not show environments
    macOS hides the environment of its own binaries (sh, sleep): those are reached through their job or not at all
    """
    if os.name == "nt" or not agent_ids:
        return []
    try:
        listing = subprocess.run(["ps", "eww", "-axo", "pid=,command="], capture_output=True, text=True,
                                 errors="replace", timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    wanted = re.compile(r"(?:^|\s)(?:%s)=(?:%s)(?=\s|$)" % ("|".join(ID_VARIABLES), "|".join(map(re.escape, agent_ids))))
    own = {os.getpid(), os.getppid()}
    return [int(line.split(None, 1)[0]) for line in listing.splitlines()
            if wanted.search(line) and int(line.split(None, 1)[0]) not in own]


def terminate(pids: list) -> list:
    """TERM > wait > KILL what is left; returns the pids still alive"""
    for pid in pids:
        _send_signal(os.kill, pid, signal.SIGTERM)
    deadline = time.monotonic() + TERMINATE_SECONDS
    while time.monotonic() < deadline and any(_is_alive(pid) for pid in pids):
        time.sleep(0.2)
    for pid in pids:
        _send_signal(os.kill, pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    time.sleep(0.2)
    return [pid for pid in pids if _is_alive(pid)]


def _is_alive(pid: int) -> bool:
    """A process that ended but was not collected by its parent yet (state Z) is not running"""
    try:
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True,
                               errors="replace", timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return True
    return bool(state) and not state.startswith("Z")


def _send_signal(send, target: int, number: int) -> None:
    try:
        send(target, number)
    except (ProcessLookupError, PermissionError):
        pass
