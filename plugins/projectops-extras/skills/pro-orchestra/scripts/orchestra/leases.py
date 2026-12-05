"""Lease lengths, lease end times and the timestamp format shared by ledger and roster"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Optional

from .refusal import Refusal

# Longest lease a claim or heartbeat may ask for (7 days); a longer one is a typo, and a huge one would overflow the date
MAX_LEASE_MINUTES = 10080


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
    """ISO 8601 text that names its zone (a time without one cannot be compared with the lease clock)"""
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def is_within_minutes(timestamp_text, minutes: float) -> bool:
    """The timestamp (ISO 8601 with its zone) is at most this many minutes old; anything unreadable counts as old"""
    if not is_timestamp_with_zone(timestamp_text):
        return False
    age = datetime.now(timezone.utc) - datetime.fromisoformat(timestamp_text)
    return age <= timedelta(minutes=minutes)


def has_passed(timestamp_text, now: Optional[datetime] = None) -> bool:
    """The time (ISO 8601 with its zone) is now or earlier; anything unreadable has not passed
    now: the clock to compare with (a datetime with its zone); default the real time
    """
    if not is_timestamp_with_zone(timestamp_text):
        return False
    return (now or datetime.now(timezone.utc)) >= datetime.fromisoformat(timestamp_text)


def bad_lease_refusal(lease_minutes) -> Refusal:
    # Shown as text: inf and nan are not valid JSON numbers
    return Refusal("bad_lease", {"lease_minutes": str(lease_minutes), "max_minutes": MAX_LEASE_MINUTES})
