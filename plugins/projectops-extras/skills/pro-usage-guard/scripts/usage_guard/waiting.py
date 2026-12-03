"""wait: sleep until a stopped profile is free, check once, answer with one JSON line (go, unknown, timeout)
Wakes at free_at + 30 s (never before the endpoint's Retry-After); unknown gets one retry after 10 minutes.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from . import timefmt
from .commands import Context, profile_not_found, check_one, fetch_snapshot, resolve_target


# Wake this long after a reset so the usage endpoint already shows the new window
WAKE_AFTER_RESET_SECONDS = 30
# unknown, or stop with no known free time: one more look after this long
RETRY_UNKNOWN_SECONDS = 600
DEFAULT_WAIT_MAX = "8h"
DURATION_PART = re.compile(r"(\d+)\s*([dhms])")
DURATION_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> timedelta:
    """"8h", "90m", "2h30m", "1d" > timedelta"""
    parts = DURATION_PART.findall(str(text).strip().lower())
    if not parts or DURATION_PART.sub("", str(text).strip().lower()).strip():
        raise ValueError(f"bad duration: {text} (use 8h, 90m, 2h30m)")
    return timedelta(seconds=sum(int(amount) * DURATION_SECONDS[unit] for amount, unit in parts))


def next_wake(verdict: str, free_at: datetime | None, now: datetime, has_retried_unknown: bool,
              retry_after: datetime | None = None) -> tuple[str, datetime | None]:
    """(outcome, wake time): go > done; unknown > one retry in 10 minutes then done;
    stop > free_at + 30 s (10 minutes when free_at is unknown); never before the endpoint's Retry-After"""
    if verdict == "go":
        return "go", None
    if verdict == "unknown" and has_retried_unknown:
        return "unknown", None
    if verdict == "unknown" or free_at is None:
        wake = now + timedelta(seconds=RETRY_UNKNOWN_SECONDS)
    else:
        wake = max(free_at, now) + timedelta(seconds=WAKE_AFTER_RESET_SECONDS)
    if retry_after and retry_after > wake:
        wake = retry_after + timedelta(seconds=WAKE_AFTER_RESET_SECONDS)
    return "retry", wake


def cmd_wait(args) -> dict:
    """Sleep until the profile is free again, then answer once: go, unknown or timeout (one JSON line at the end)"""
    started = timefmt.utc_now()
    deadline = started + parse_duration(args.max or DEFAULT_WAIT_MAX)
    has_retried_unknown, checks = False, 0
    while True:
        context = Context(args.lang)
        profile, via = resolve_target(args, context)
        if profile is None:
            return {**profile_not_found([args.agent or args.profile], context), **via}
        now = timefmt.utc_now()
        result = check_one(profile, fetch_snapshot(profile, context.section), context, now, args.model)
        checks += 1
        free_at = datetime.fromisoformat(result["free_at"].replace("Z", "+00:00")) if result["free_at"] else None
        retry_after = datetime.fromisoformat(result["retry_after"].replace("Z", "+00:00")) if result["retry_after"] else None
        outcome, wake = next_wake(result["verdict"], free_at, now, has_retried_unknown, retry_after)
        waited = {"waited_minutes": int((now - started).total_seconds() // 60), "checks": checks, **via}
        if outcome in ("go", "unknown"):
            return {**result, **waited, "code": outcome}
        if wake > deadline:
            return {**result, **waited, "code": "timeout", "verdict": result["verdict"],
                    "summary": context.strings.text("wait.timeout", summary=result["summary"],
                                                    max=args.max or DEFAULT_WAIT_MAX),
                    "next": context.strings.text("wait.next_timeout")}
        has_retried_unknown = has_retried_unknown or result["verdict"] == "unknown"
        time.sleep(max(0.0, (wake - timefmt.utc_now()).total_seconds()))
