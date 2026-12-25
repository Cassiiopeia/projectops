"""When an account fills up at its current pace: readings of each lead check, kept in the run, compared with the reset
"Full" is the owner's usage-guard cap in force until the reset (100 without one)
Only the five-hour window; a longer window fills too slowly for a run to steer by
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Iterable, Optional

from . import ledger, roster, statuses, store, usage

READINGS_FILE_NAME = "usage_readings.json"
# The pace is read over this much of the recent past, and needs readings at least this far apart (minutes)
LOOKBACK_MINUTES = 60
MINIMUM_SPAN_MINUTES = 5
# Readings of one window move their reset time by less than this (minutes)
SAME_WINDOW_MINUTES = 10
FULL_PERCENT = 100.0


def record_and_warn(run: Path, profiles: Iterable, has_other_room: bool, now: Optional[float] = None) -> list:
    """Stores this reading of every profile the run works on > one warning line per account that fills before its reset"""
    now = time.time() if now is None else now
    running = _running_by_profile(run)
    used_profiles = [profile for profile in profiles
                     if profile.profile_alias in running and profile.is_usable and profile.five_hour]
    path = Path(run) / READINGS_FILE_NAME
    lines = []
    with store.locked(path):
        kept = store.read_json(path, {})
        for profile in used_profiles:
            window, alias = profile.five_hour, profile.profile_alias
            if window.used_percent is None or window.resets_in_minutes is None:
                continue
            reading = [now, window.used_percent, now + window.resets_in_minutes * 60]
            recent = [row for row in kept.get(alias, []) if now - row[0] <= LOOKBACK_MINUTES * 60]
            line = _line(alias, recent, reading, running[alias], has_other_room, _cap_schedule(alias))
            if line:
                lines.append(line)
            kept[alias] = [*recent, reading]
        store.write_json(path, kept)
    return lines


def _cap_schedule(alias: str) -> list:
    """[[minutes from now, cap]] of the five-hour window from usage-guard; 100 all along when it cannot answer"""
    try:
        schedule = usage.check(alias).get("cap_schedule", {}).get(usage.FIVE_HOUR_WINDOW_NAME)
    except usage.UsageGuardError:
        schedule = None
    return schedule or [[0, FULL_PERCENT]]


def _minutes_to_cap(used: float, rate: float, reset_minutes: float, schedule: list) -> Optional[tuple]:
    """(minutes until the usage meets the cap in force then, that cap); None when the reset comes first"""
    ends = [start for start, _ in schedule[1:]] + [reset_minutes]
    for (start, cap), end in zip(schedule, ends):
        minutes = max(start, (cap - used) / rate)
        if minutes < min(end, reset_minutes):
            return minutes, cap
    return None


def _line(alias: str, earlier: list, reading: list, running: int, has_other_room: bool, schedule: list) -> Optional[str]:
    """None while the pace cannot be read, or when the reset comes first"""
    now, used, resets_at = reading
    same_window = [row for row in earlier if abs(row[2] - resets_at) <= SAME_WINDOW_MINUTES * 60
                   and row[1] <= used and now - row[0] >= MINIMUM_SPAN_MINUTES * 60]
    if not same_window:
        return None
    first = min(same_window, key=lambda row: row[0])
    span_minutes = (now - first[0]) / 60
    rate = (used - first[1]) / span_minutes
    reset_minutes = (resets_at - now) / 60
    met = _minutes_to_cap(used, rate, reset_minutes, schedule) if rate > 0 else None
    if met is None:
        return None
    full_minutes, cap = met
    fits = int(running * full_minutes / reset_minutes)
    room = ("another allowed account has room" if has_other_room else "no other allowed account has room")
    limit = "is full" if cap >= FULL_PERCENT else f"meets its {cap:g}% cap"
    when = f"in about {round(full_minutes)} min at this pace" if full_minutes >= 1 else "now"
    return (f"{alias} {limit} {when}, {round(reset_minutes - full_minutes)} min before its reset "
            f"({first[1]:g}% to {used:g}% in {round(span_minutes)} min); {room}. "
            + (f"About {fits} of the {running} running workers fit until the reset" if fits
               else f"Not even one of the {running} running workers lasts until the reset") + " (your call)")


def _running_by_profile(run: Path) -> dict:
    """{account alias: active tasks whose agent runs on it}"""
    found: dict = {}
    for task in ledger.list_tasks(run):
        if task["status"] not in statuses.ACTIVE_STATUSES or not task.get("agent_id"):
            continue
        agent = roster.agent_by_id(run, task["agent_id"])
        if agent and agent.profile:
            found[agent.profile] = found.get(agent.profile, 0) + 1
    return found
