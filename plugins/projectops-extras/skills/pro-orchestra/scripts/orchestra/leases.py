"""Lease lengths, lease end times and the timestamp format shared by ledger and roster"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Optional

from .refusal import Refusal

# Longest lease a claim or heartbeat may ask for (7 days); a longer one is a typo, and a huge one would overflow the date
MAX_LEASE_MINUTES = 10080
# ISO 8601 UTC designator and the offset it stands for
UTC_DESIGNATOR = "Z"
UTC_OFFSET_TEXT = "+00:00"


def now_text() -> str:
    """Current UTC time, e.g. 2026-12-06T10:00:00+00:00"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def lease_end_text(lease_minutes: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=lease_minutes)).isoformat(timespec="seconds")


def is_valid_lease_minutes(value) -> bool:
    """Minutes above 0 and at most MAX_LEASE_MINUTES; bool, inf and nan are refused"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return 0 < value <= MAX_LEASE_MINUTES


def is_timestamp_with_zone(value: Optional[str]) -> bool:
    """ISO 8601 text that names its zone (a time without one cannot be compared with the lease clock); a trailing Z is UTC"""
    return parse_timestamp(value) is not None


def parse_timestamp(value) -> Optional[datetime]:
    """ISO 8601 text with its zone > datetime; None when it is not text, unreadable or has no zone
    A trailing Z is read as +00:00 (fromisoformat accepts Z only from Python 3.11)
    """
    if not isinstance(value, str):
        return None
    text = value[:-1] + UTC_OFFSET_TEXT if value.endswith(UTC_DESIGNATOR) else value
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def is_within_minutes(timestamp_text, minutes: float) -> bool:
    """The timestamp (ISO 8601 with its zone) is at most this many minutes old; anything unreadable counts as old"""
    moment = parse_timestamp(timestamp_text)
    if moment is None:
        return False
    age = datetime.now(timezone.utc) - moment
    return age <= timedelta(minutes=minutes)


def minutes_since(timestamp_text) -> Optional[float]:
    """Minutes between an ISO 8601 time and now; None when it cannot be read"""
    moment = parse_timestamp(timestamp_text)
    return None if moment is None else (datetime.now(timezone.utc) - moment).total_seconds() / 60


def has_passed(timestamp_text, now: Optional[datetime] = None) -> bool:
    """The time (ISO 8601 with its zone) is now or earlier; anything unreadable has not passed
    now: the clock to compare with (a datetime with its zone); default the real time
    """
    moment = parse_timestamp(timestamp_text)
    if moment is None:
        return False
    return (now or datetime.now(timezone.utc)) >= moment


def bad_lease_refusal(lease_minutes) -> Refusal:
    # Shown as text: inf and nan are not valid JSON numbers
    return Refusal("bad_lease", {"lease_minutes": str(lease_minutes), "max_minutes": MAX_LEASE_MINUTES})
