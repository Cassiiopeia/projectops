"""Shared usage state per profile in ~/.projectops/work/usage-guard/ (all sessions and the hook; no tokens or emails)
Reading kept through endpoint errors: Orca (MIT) src/main/rate-limits/service/service-result-policy.ts; calls held until
Retry-After: Paseo (Apache-2.0) plugins/claude-usage-source/server/rate-limit.ts. Both ported to Python with changes
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .pace import window_length
from .projectops_paths import work_dir
from .snapshot import (STATUS_NETWORK, STATUS_OK, STATUS_RATE_LIMITED, STATUS_RENEWS_ON_START, STATUS_SERVER, WINDOW_FIVE_HOUR, ProfileRef,
                       UsageSnapshot, Window, failed, parse_time, to_percent, to_utc_iso)

# Folder name under work/ (shared readings must survive across sessions)
STATE_SKILL_FOLDER = "usage-guard"
# Optional override for tests and trials
STATE_FOLDER_ENV = "PRO_USAGE_GUARD_STATE"
# Reuse another session's successful reading this fresh instead of calling again (fewer 429s, not a polling cache)
SHARE_FRESH_SECONDS = 60
# Recent successful readings kept for the burn rate
HISTORY_KEPT = 6
# Failures that say nothing about the account, only about the endpoint right now
TRANSIENT_STATUSES = (STATUS_RATE_LIMITED, STATUS_SERVER, STATUS_NETWORK)
HELD_BACK_DETAIL = "waiting for Retry-After"
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
PRIVATE_FILE_MODE, PRIVATE_FOLDER_MODE = 0o600, 0o700
SECONDS_PER_HOUR = 3600


def state_folder() -> Path:
    override = os.environ.get(STATE_FOLDER_ENV)
    # No old folder to move, and the hook's 3-second budget must not run the one-time layout migration
    return Path(override).expanduser() if override else work_dir(STATE_SKILL_FOLDER, should_migrate=False)


def state_file(ref: ProfileRef) -> Path:
    """Keyed by the default alias (claude:.claude-b > claude_.claude-b.json), so renaming an alias keeps it"""
    return state_folder() / f"{SAFE_NAME.sub('_', ref.default_alias)}.json"


def load(ref: ProfileRef) -> dict:
    try:
        data = json.loads(state_file(ref).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(ref: ProfileRef, data: dict) -> None:
    folder = state_folder()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, PRIVATE_FOLDER_MODE)
    path = state_file(ref)
    # Unique temp name per writer (sessions and threads), then an atomic rename
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, PRIVATE_FILE_MODE)
    os.replace(temporary, path)


# Before a live read

def shared(ref: ProfileRef, alias: str, now: datetime) -> UsageSnapshot | None:
    """Another session's successful reading from the last 60 s, or None
    A reading whose window has reset since is not reused: answering without that window reads as unknown
    """
    last = load(ref)
    fetched_at = parse_time(last.get("fetched_at"))
    if last.get("last_error") or not fetched_at or not timedelta(0) <= now - fetched_at <= timedelta(seconds=SHARE_FRESH_SECONDS):
        return None
    windows = _saved_windows(last)
    if not windows or any(window.resets_at and window.resets_at <= now for window in windows):
        return None
    return UsageSnapshot(ref.provider, alias, ref.path, plan=last.get("plan"), windows=windows,
                         extra_usage=last.get("extra_usage"), fetched_at=fetched_at, is_shared=True)


def retry_at(ref: ProfileRef, now: datetime) -> datetime | None:
    """Saved Retry-After still in the future, else None"""
    moment = parse_time(load(ref).get("retry_at"))
    return moment if moment and moment > now else None


def held_back(ref: ProfileRef, alias: str, until: datetime) -> UsageSnapshot:
    """The call that would be made inside Retry-After: not made, reported as rate_limited"""
    return failed(ref, alias, STATUS_RATE_LIMITED, "rate_limited", detail=HELD_BACK_DETAIL, retry_at=until)


# After a live read

def record(ref: ProfileRef, snapshot: UsageSnapshot, now: datetime, rates: dict[str, float]) -> UsageSnapshot:
    """Save a good reading (and its history); on a transient failure save the error and answer with an estimate"""
    if snapshot.is_shared or snapshot.is_stale:
        return snapshot
    try:
        last = load(ref)
        if snapshot.status == STATUS_OK:
            entry = {"at": to_utc_iso(now), "windows": {window.name: [window.used_percent, to_utc_iso(window.resets_at)]
                                                        for window in snapshot.windows}}
            history = ([item for item in last.get("history", []) if isinstance(item, dict)] + [entry])[-HISTORY_KEPT:]
            _write(ref, {"provider": snapshot.provider, "plan": snapshot.plan, "fetched_at": to_utc_iso(now),
                         "windows": [window.to_dict() for window in snapshot.windows], "history": history,
                         "extra_usage": snapshot.extra_usage, "last_error": None, "retry_at": None})
            return snapshot
        # A profile nothing ran on since its last reading: the same figures, restarted at a passed reset
        if snapshot.status == STATUS_RENEWS_ON_START:
            return estimate(snapshot, last, now, rates, is_idle=True)
        if snapshot.status not in TRANSIENT_STATUSES:
            return snapshot
        if snapshot.failure_detail != HELD_BACK_DETAIL:
            _write(ref, {**last, "last_error": {"status": snapshot.status, "at": to_utc_iso(now),
                                                "detail": snapshot.failure_detail},
                         "retry_at": to_utc_iso(snapshot.retry_at) if snapshot.retry_at else last.get("retry_at")})
    except OSError:
        return snapshot
    return estimate(snapshot, last, now, rates)


def estimate(snapshot: UsageSnapshot, last: dict, now: datetime, rates: dict[str, float],
             is_idle: bool = False) -> UsageSnapshot:
    """Last reading + elapsed hours x burn rate; a window past its reset restarts at 0 from the reset. No reading > as is"""
    fetched_at = parse_time(last.get("fetched_at"))
    saved = _saved_windows(last)
    if not fetched_at or not saved:
        return snapshot
    windows = []
    for window in saved:
        rate = 0.0 if is_idle else burn_rate(last.get("history", []), window, rates)
        if window.resets_at and window.resets_at <= now:
            used = (now - window.resets_at).total_seconds() / SECONDS_PER_HOUR * rate
            length = window_length(window.name)
            next_reset = window.resets_at + length if length else None
        else:
            used = (window.used_percent or 0) + (now - fetched_at).total_seconds() / SECONDS_PER_HOUR * rate
            next_reset = window.resets_at
        estimated = Window(window.name, to_percent(used), next_reset, window.label, window.scope)
        estimated.estimate = {"last_used_percent": window.used_percent, "rate_per_hour": round(rate, 2),
                              "is_after_reset": bool(window.resets_at and window.resets_at <= now)}
        windows.append(estimated)
    return UsageSnapshot(snapshot.provider, snapshot.profile_alias, snapshot.profile_path, plan=last.get("plan"),
                         windows=windows, extra_usage=last.get("extra_usage"), retry_at=snapshot.retry_at,
                         is_stale=True, stale_error=snapshot.status, failure_detail=snapshot.failure_detail,
                         fetched_at=fetched_at)


def burn_rate(history: list, window: Window, rates: dict[str, float]) -> float:
    """Percent points per hour from the oldest and newest saved readings of this window in the same reset period;
    one reading or none > the configured default (five_hour vs. everything else)"""
    points = []
    for item in history if isinstance(history, list) else []:
        value = item.get("windows", {}).get(window.name) if isinstance(item, dict) else None
        moment = parse_time(item.get("at")) if isinstance(item, dict) else None
        if moment and isinstance(value, list) and len(value) == 2 and value[1] == to_utc_iso(window.resets_at):
            points.append((moment, value[0]))
    if len(points) >= 2:
        (first_at, first_used), (last_at, last_used) = points[0], points[-1]
        hours = (last_at - first_at).total_seconds() / SECONDS_PER_HOUR
        if hours > 0 and first_used is not None and last_used is not None:
            return max(0.0, (last_used - first_used) / hours)
    return rates["five_hour"] if window.name == WINDOW_FIVE_HOUR else rates["long"]


def _saved_windows(last: dict) -> list[Window]:
    return [Window(item.get("name"), item.get("used_percent"), parse_time(item.get("resets_at")),
                   item.get("label") or item.get("name"), item.get("scope") or "account")
            for item in last.get("windows", []) if isinstance(item, dict) and item.get("name")]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
