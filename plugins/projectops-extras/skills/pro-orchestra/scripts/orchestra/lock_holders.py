"""Can the holder of a computer lock still give it back? Decided from the run's ledger and the app, never guessed"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

from . import app_state, ledger, limit_signals, roster, runtimes, statuses, stop_processes, store

DEAD, ALIVE, UNKNOWN = "dead", "alive", "unknown"
# Commands a lock is typically held for; a build left running under a lock keeps it until it ends
BUILD_PATTERN = re.compile(r"xcodebuild|flutter(_tools\.snapshot)?\s+(build|test|run|analyze)|gradlew|GradleWrapperMain|GradleWorkerMain"
                           r"|\bmvn\b|cargo\s+(build|test)|\bpytest\b|npm\s+(test|run)|node\s+--test|docker\s+build")

# Short-lived commands that drive a device or browser (not servers left behind: adb fork-server, maestro mcp)
DEVICE_USE_PATTERN = re.compile(r"\bmaestro\b.*\s(test|hierarchy|screenshot)\b|simctl\s+(io|launch|install|openurl|ui|terminate)"
                                r"|\badb\b.*\s(shell|exec-out|install|push|pull)\b|flutter(_tools\.snapshot)?\s+(run|drive|test)"
                                r"|launch_cli\.py|projectops_cli\.py\s+launch|xcodebuild")


def is_limit_stopped(run: Path, agent_id: str) -> bool:
    """A task of this agent is marked as stopped at a usage limit that has not reset yet"""
    for task in ledger.list_tasks(run):
        mark = task.get("limit_stop")
        if task.get("agent_id") == agent_id and mark and (mark.get("resets_at") is None or mark["resets_at"] > time.time()):
            return True
    return False


def verdict(run: Path, agent_id: str) -> tuple:
    """(DEAD | ALIVE | UNKNOWN, why)"""
    if is_limit_stopped(run, agent_id):
        return DEAD, "stopped at its usage limit (ledger)"
    if app_state.ended_ids(run, [agent_id]):
        return DEAD, "the app closed or archived it"
    if any(task.get("agent_id") == agent_id and task["status"] == statuses.STATUS_INTERRUPTED for task in ledger.list_tasks(run)):
        return DEAD, "its task is interrupted (ledger)"
    agent = roster.agent_by_id(run, agent_id)
    runtime = runtimes.get(agent.runtime) if agent and agent.runtime else None
    states = runtime.live_states() if runtime else None
    ref = agent.runtime_ref or agent_id if agent else agent_id
    if not isinstance(states, dict) or ref not in states:
        return UNKNOWN, "the app cannot say whether it runs"
    if states[ref]:
        return ALIVE, "it is running"
    root = store.root_of(run)
    if limit_signals.check(run, agent, root, limit_signals.reading()).state == "limited":
        return DEAD, "idle and its account is at the usage limit"
    return UNKNOWN, "it is idle, with no sign that it stopped for good"


def has_running_build(agent_id: str) -> bool:
    """A build started by this agent is still running (found by the agent id in its environment)"""
    return _has_running_command(agent_id, BUILD_PATTERN, True)


def is_driving_device(agent_id: str) -> bool:
    """A device or browser command of this agent runs right now; False when that cannot be seen"""
    return _has_running_command(agent_id, DEVICE_USE_PATTERN, False)


def _has_running_command(agent_id: str, pattern, is_match_on_error: bool) -> bool:
    pids = stop_processes.pids_of({agent_id})
    if not pids or os.name == "nt":
        return False
    try:
        listing = subprocess.run(["ps", "-o", "command=", "-p", ",".join(map(str, pids))], capture_output=True, text=True,
                                 errors="replace", timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return is_match_on_error
    return any(pattern.search(line) for line in listing.splitlines())
