"""Has a session stopped at its usage limit? Only proof counts: silence alone never does, and an unreadable usage is unknown

Proof A: nothing was answered since the limit error or usage-guard's refusal of a prompt, and the account's window is full.
Proof B (no such record): the window is full, nothing was written for QUIET_MINUTES, the runtime says the agent is not
running, and no job of that agent is still alive.
Proof C (the owner's cap, below full): usage-guard says stop for the account and proof A's record or proof B's silence holds.
"""
from __future__ import annotations

import dataclasses
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import detached, roster, runtimes, session_transcript, store, usage
from .projectops_paths import work_dir

FULL_PERCENT = 100
# Near the line a shared reading is renewed this often, far from it less often (seconds)
NEAR_TTL_SECONDS = 120
FAR_TTL_SECONDS = 600
NEAR_PERCENT = 70
NEAR_MINUTES_LEFT = 60
QUIET_MINUTES = 10
READING_FILE_NAME = "usage_reading.json"
# Windows that stop the whole account
ACCOUNT_SCOPES = (None, "account")


# Usage, one reading shared by every run's watcher

def reading_path() -> Path:
    return work_dir("orchestra") / READING_FILE_NAME


def reading(is_forced: bool = False) -> dict:
    """{"at": epoch, "profiles": {alias: [{name, percent, resets_at, minutes_left}]}}; an unknown profile is left out
    minutes_left: until the window is full at the speed since the reading before, None when it is not growing
    """
    path = reading_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with store.locked(path):
        saved = store.read_json(path, {})
        if not is_forced and saved and time.time() - saved.get("at", 0) < _ttl(saved):
            return saved
        try:
            rows = usage.status()
        except usage.UsageGuardError:
            return {"at": time.time(), "profiles": {}}
        fresh = {"at": time.time(), "profiles": {row.profile_alias: _windows(row, saved) for row in rows
                                                if row.status == usage.STATUS_OK and not row.is_estimated},
                 "plans": {row.profile_alias: [row.provider, row.plan] for row in rows if row.plan}}
        store.write_json(path, fresh, 0o600)
        return fresh


def _windows(row: usage.ProfileUsage, before: dict) -> list:
    now = time.time()
    previous = {window["name"]: window for window in before.get("profiles", {}).get(row.profile_alias, [])}
    windows = []
    for window in row.windows:
        if window.scope not in ACCOUNT_SCOPES or window.used_percent is None:
            continue
        old = previous.get(window.name)
        minutes = (now - before.get("at", now)) / 60
        speed = (window.used_percent - old["percent"]) / minutes if old and minutes > 0 else 0
        windows.append({"name": window.name, "percent": window.used_percent,
                        "resets_at": None if window.resets_in_minutes is None else now + window.resets_in_minutes * 60,
                        "minutes_left": (FULL_PERCENT - window.used_percent) / speed if speed > 0 else None})
    return windows


def _ttl(saved: dict) -> int:
    is_near = any(window["percent"] >= NEAR_PERCENT
                  or (window["minutes_left"] is not None and window["minutes_left"] <= NEAR_MINUTES_LEFT)
                  for windows in saved.get("profiles", {}).values() for window in windows)
    return NEAR_TTL_SECONDS if is_near else FAR_TTL_SECONDS


def saved_minutes_left(alias: Optional[str]) -> Optional[float]:
    """Minutes until the profile's five_hour window is full, from the watcher's last reading while it is fresh"""
    saved = store.read_json(reading_path(), {})
    if time.time() - saved.get("at", 0) >= FAR_TTL_SECONDS:
        return None
    return next((window["minutes_left"] for window in saved.get("profiles", {}).get(alias or "", [])
                 if window["name"] == usage.FIVE_HOUR_WINDOW_NAME), None)


def fullest(windows: list) -> Optional[dict]:
    return max(windows, key=lambda window: window["percent"], default=None)


# The owner's rules (caps below a full window), asked of usage-guard itself

def is_account_free(alias: Optional[str]) -> bool:
    """usage-guard says go; False on stop and when it cannot say, so nobody is woken into a capped account"""
    if not alias:
        return False
    try:
        return usage.check(alias)["verdict"] == "go"
    except usage.UsageGuardError:
        return False


def cap_stop(alias: Optional[str]) -> Optional[dict]:
    """The window that makes usage-guard refuse this account > {name, percent, resets_at}; None unless it says stop"""
    if not alias:
        return None
    try:
        answer = usage.check(alias)
    except usage.UsageGuardError:
        return None
    blocking = answer.get("blocking") or []
    if answer["verdict"] != "stop" or not blocking:
        return None
    return {"name": blocking[0].get("window"), "percent": blocking[0].get("used_percent"),
            "resets_at": _epoch(answer.get("free_at"))}


def _epoch(iso_time: Optional[str]) -> Optional[float]:
    """usage-guard time (2026-01-01T00:00:00Z) > epoch seconds"""
    return datetime.fromisoformat(iso_time.replace("Z", "+00:00")).timestamp() if iso_time else None


# Proof for one agent

@dataclasses.dataclass(frozen=True)
class Verdict:
    """state: limited | working | unknown | unproven (full and silent, no transcript to prove it); proof: A | B"""
    state: str
    proof: Optional[str] = None
    window: Optional[dict] = None


def transcript_of(agent: roster.AgentRef, repo_root) -> Optional[Path]:
    found = agent.transcript or session_transcript.find_transcript(agent.session_id, agent.profile, repo_root)
    return Path(found) if found and Path(found).is_file() else None


def check(run: Path, agent: roster.AgentRef, repo_root, read: dict) -> Verdict:
    """One agent against the shared reading; a full window is read again before it is believed"""
    transcript = transcript_of(agent, repo_root)
    has_error = bool(transcript) and runtimes.limit_in_transcript(transcript)
    window = fullest(read["profiles"].get(agent.profile or "", []))
    if has_error and (window is None or window["percent"] < FULL_PERCENT):
        window = fullest(reading(is_forced=True)["profiles"].get(agent.profile or "", []))
    if window is None:
        return Verdict("unknown")
    if window["percent"] < FULL_PERCENT:
        # usage-guard is asked only for a session that stands still. A recorded limit or refusal stands for itself:
        # heartbeats keep such a session "running" and not quiet
        is_standing = has_error or (_is_quiet(run, agent, transcript) and is_stopped_running(agent) and not _has_live_job(run, agent))
        stopped_by_cap = cap_stop(agent.profile) if is_standing else None
        return Verdict("limited", "C", stopped_by_cap) if stopped_by_cap else Verdict("working", window=window)
    if has_error:
        return Verdict("limited", "A", window)
    if transcript is None and is_stopped_running(agent) and not _has_live_job(run, agent):
        return Verdict("unproven", window=window)
    if _is_quiet(run, agent, transcript) and is_stopped_running(agent) and not _has_live_job(run, agent):
        return Verdict("limited", "B", window)
    return Verdict("working", window=window)


def _is_quiet(run: Path, agent: roster.AgentRef, transcript: Optional[Path]) -> bool:
    """A transcript that has not grown; without one nothing is proven"""
    return bool(transcript) and time.time() - transcript.stat().st_mtime >= QUIET_MINUTES * 60


def is_stopped_running(agent: roster.AgentRef) -> bool:
    runtime = runtimes.get(agent.runtime or "")
    return runtime is not None and runtime.is_running(agent.runtime_ref or agent.agent_id) is False


def _has_live_job(run: Path, agent: roster.AgentRef) -> bool:
    for path in (run / "jobs").glob("*.json"):
        job = store.read_json(path, {})
        if (job.get("owner_agent_id") == agent.agent_id and job.get("status") == "running" and job.get("pid")
                and detached.process_start(job["pid"]) == job.get("pid_started_at")):
            return True
    return False
