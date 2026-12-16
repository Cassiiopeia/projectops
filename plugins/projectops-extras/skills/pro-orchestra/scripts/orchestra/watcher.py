"""One small process per run, no model: it notices that the lead or a worker is near or at its usage limit

It never needs the stopped session's turn: it reads the usage and the transcript, then tells, wakes, or waits for the
reset. One per run (watcher.json holds its pid and start time); any status or lead check starts it again when it died.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import (config, detached, inbox, ledger, limit_signals, project, roster, runtimes, seat, stops, store, successor)
from .defaults import LEAD_ROLE_NAME

STATE_FILE_NAME = "watcher.json"
TICK_SECONDS = 120
# A run nothing changed in for this long has no watcher left, unless it waits for a reset
IDLE_END_SECONDS = 24 * 3600
WARN_PERCENT = 80
WARN_MINUTES_LEFT = 30
HANDOVER_PERCENT = 90
ON_LIMIT_WAIT = "wait"
ON_LIMIT_TELL = "tell"
ON_LIMIT_SUCCESSOR = "successor"
# Sessions the watcher may start by itself in a day; after that it only tells
STARTS_PER_DAY = 2
DAY_SECONDS = 24 * 3600
NOTIFY_TIMEOUT_SECONDS = 10


def state_path(run: Path) -> Path:
    return Path(run) / STATE_FILE_NAME


def is_alive(state: dict) -> bool:
    pid = state.get("pid")
    return bool(pid) and detached.process_start(pid) == state.get("pid_started_at")


def ensure_started(run: Path, effective) -> bool:
    """Start the run's watcher when none runs; True when one was started now"""
    run = Path(run)
    if effective.get("lead.watch") == "off" or store.closed_at_of(run) is not None or os.name == "nt":
        return False
    with store.locked(state_path(run)):
        state = store.read_json(state_path(run), {})
        if state.get("is_off") or is_alive(state):
            return False
        pid = detached.start_cli(["watch", "--loop", str(run)])
        store.write_json(state_path(run), {**state, "pid": pid, "pid_started_at": detached.process_start(pid)}, 0o600)
    return True


def _change_state(run: Path, change) -> None:
    with store.locked(state_path(run)):
        state = store.read_json(state_path(run), {})
        change(state)
        store.write_json(state_path(run), state, 0o600)


def should_end(run: Path, state: dict) -> bool:
    if not run.is_dir() or store.closed_at_of(run) is not None or stops.is_stopped(run) or state.get("is_off"):
        return True
    if state.get("waiting"):
        return False
    changed = max((path.stat().st_mtime for path in run.glob("*.json") if path.name != STATE_FILE_NAME), default=0)
    return time.time() - changed > IDLE_END_SECONDS


def loop(run: Path) -> None:
    run = Path(run)
    while True:
        state = store.read_json(state_path(run), {})
        # Another watcher took the file over
        if state.get("pid") not in (None, os.getpid()) or should_end(run, state):
            return
        try:
            tick(run)
        except (store.StoreError, store.LockTimeoutError, OSError, ValueError) as error:
            _change_state(run, lambda saved: saved.update(last_error=type(error).__name__))
        time.sleep(TICK_SECONDS)


# One look

def tick(run: Path) -> list:
    """Check the lead and every busy worker once > act; returns what was done"""
    root = store.root_of(run)
    effective = config.load(project.detect(root)) if root else config.load(project.detect(run))
    read = limit_signals.reading()
    done: list = []
    holder = seat.holder_entry(run)
    lead = roster.agent_by_id(run, holder["agent_id"]) if holder else None
    on_limit = effective.get("lead.on_limit")

    def at_limit(agent, who, verdict, task=None):
        return _at_limit(run, agent, who, verdict, on_limit, effective, root, task)

    if lead is not None:
        verdict = limit_signals.check(run, lead, root, read)
        if verdict.state == "limited":
            done += at_limit(lead, LEAD_ROLE_NAME, verdict)
        else:
            _change_state(run, lambda state: state.update(stopped_why=None))
            done += _near_limit(run, lead, read)
    for task in ledger.list_tasks(run):
        if task.get("status") not in ledger.ACTIVE_STATUSES or not task.get("agent_id") or task.get("machine"):
            continue
        worker = roster.agent_by_id(run, task["agent_id"])
        runtime = runtimes.get(worker.runtime or "") if worker else None
        # An in-process worker shares the lead's account and session
        if runtime is None or not runtime.is_separate_session or stops.is_stopped(run, task["id"], worker.agent_id):
            continue
        verdict = limit_signals.check(run, worker, root, read)
        if verdict.state == "limited":
            done += at_limit(worker, task["id"], verdict, task)
    return done + _wake_after_reset(run, read)


def _near_limit(run: Path, lead, read: dict) -> list:
    """Say it once per window: at the warning line, and again at the handover line"""
    window = limit_signals.fullest(read["profiles"].get(lead.profile or "", []))
    if window is None:
        return []
    left = window["minutes_left"]
    if window["percent"] >= HANDOVER_PERCENT:
        line, order = "handover", "Run `lead check` now and hand over while there is room."
    elif window["percent"] >= WARN_PERCENT or (left is not None and left <= WARN_MINUTES_LEFT):
        line, order = "warning", "Start no new worker on this account and bring workers that can wait to a save point."
    else:
        return []
    speed = "" if left is None else f", full in about {left:.0f} min at this speed"
    text = f"usage {line}: {lead.profile} {window['name']} at {window['percent']:g}%{speed}. {order}"
    return _say_once(run, f"{line}:{lead.profile}:{_event_of(window)}", text)


def _start_successor(run: Path, root, effective, agent, who: str, task) -> tuple:
    """(what was done, on_limit to fall back to) with the daily cap on sessions started without a person"""
    now = time.time()
    starts = [at for at in store.read_json(state_path(run), {}).get("starts", []) if now - at < DAY_SECONDS]
    if len(starts) >= STARTS_PER_DAY:
        return f"No successor: {STARTS_PER_DAY} were already started today.", ON_LIMIT_TELL
    agent_id, alias, problem = successor.start(run, root, effective, agent, who, task)
    if agent_id is None:
        # Without room or an app, waiting for the reset is what is left
        return f"No successor: {problem}.", ON_LIMIT_WAIT
    _change_state(run, lambda state: state.update(starts=[*starts, now]))
    return f"A successor was started on {alias} (agent {agent_id}).", None


def _at_limit(run: Path, agent, who: str, verdict, on_limit: str, effective, root, task) -> list:
    """Once per agent and window: tell, then start a successor or remember to wake it after the reset, as on_limit says"""
    key = f"limit:{who}:{_event_of(verdict.window)}"
    if key in store.read_json(state_path(run), {}).get("said", []):
        return []
    reset = verdict.window["resets_at"]
    when = "an unknown time" if reset is None else time.strftime("%m-%d %H:%M", time.localtime(reset))
    who_text = "the lead" if who == LEAD_ROLE_NAME else f"the worker of {who}"
    started_text = ""
    if on_limit == ON_LIMIT_SUCCESSOR:
        started_text, on_limit = _start_successor(run, root, effective, agent, who, task)
    plan = f"It is woken after the reset at {when}." if on_limit == ON_LIMIT_WAIT else "" if on_limit is None else (
        f"Reset at {when}. In any other session of this project say: take over as lead (orchestra_cli.py lead take --force)."
        if who == LEAD_ROLE_NAME else f"Reset at {when}. Its task stays with its save point, branch and worktree.")
    plan = " ".join(part for part in (started_text, plan) if part)
    text = f"usage limit: {who_text} ({agent.profile}) stopped, proof {verdict.proof}. {plan}"
    _change_state(run, lambda state: state.update(stopped_why=text if who == LEAD_ROLE_NAME and on_limit else None))
    if on_limit == ON_LIMIT_WAIT:
        _change_state(run, lambda state: state.setdefault("waiting", []).append(
            {"who": who, "agent_id": agent.agent_id, "profile": agent.profile, "window": verdict.window["name"]}))
    done = _say_once(run, key, text, is_lead_stopped=who == LEAD_ROLE_NAME)
    if who == LEAD_ROLE_NAME:
        notify(f"projectops run {run.name}: the lead hit its usage limit. {plan}")
    return done


def _wake_after_reset(run: Path, read: dict) -> list:
    """One stopped agent per tick, the lead first, and only when a fresh reading shows room again"""
    waiting = store.read_json(state_path(run), {}).get("waiting") or []
    for entry in sorted(waiting, key=lambda item: item["who"] != LEAD_ROLE_NAME):
        windows = read["profiles"].get(entry["profile"], [])
        window = next((item for item in windows if item["name"] == entry["window"]), None)
        if window is None or window["percent"] >= limit_signals.FULL_PERCENT:
            continue
        agent = roster.agent_by_id(run, entry["agent_id"])
        text = ("The usage limit has reset. Continue where you stopped: run `lead check`, then `lead inbox`."
                if entry["who"] == LEAD_ROLE_NAME else
                "The usage limit has reset. Continue your task from your save point and report.")
        if agent is None or not _send(agent, text):
            notify(f"projectops run {run.name}: the limit has reset, but {entry['who']} could not be woken.")
        _change_state(run, lambda state: state.update(waiting=[item for item in state.get("waiting", []) if item != entry]))
        return [f"woke {entry['who']}"]
    return []


# Saying it

def _event_of(window: dict) -> str:
    """The same window period: its name and reset time, to the nearest hour"""
    reset = window["resets_at"]
    return f"{window['name']}:{'?' if reset is None else round(reset / 3600)}"


def _say_once(run: Path, key: str, text: str, is_lead_stopped: bool = False) -> list:
    """Into the inbox (kept for whoever leads next) and, when the lead can read it, to the lead"""
    if key in store.read_json(state_path(run), {}).get("said", []):
        return []
    _change_state(run, lambda state: state.setdefault("said", []).append(key))
    if not inbox.text_refusal(text):
        inbox.add(run, "watcher", "report", None, text)
    holder = seat.holder_entry(run)
    if not is_lead_stopped and holder:
        lead = roster.agent_by_id(run, holder["agent_id"])
        if lead is not None:
            _send(lead, text)
    return [text]


def _send(agent, text: str) -> bool:
    command = runtimes.wake_command(agent.runtime, agent.runtime_ref or agent.agent_id, text) if agent.runtime else None
    if command is None:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def notify(text: str) -> bool:
    """A system notification, for when no session can tell the user; the text is passed as an argument, never as script"""
    if sys.platform == "darwin":
        command = ["osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title "projectops"',
                   "-e", "end run", text]
    elif shutil.which("notify-send"):
        command = ["notify-send", "projectops", text]
    else:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=NOTIFY_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
