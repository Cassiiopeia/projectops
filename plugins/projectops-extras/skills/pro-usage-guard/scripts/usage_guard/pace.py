"""Window lengths and the pace check (used vs. the share of the window already gone)"""
from __future__ import annotations

from datetime import datetime, timedelta

from .snapshot import WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY, WINDOW_WEEKLY_PREFIX

# Window length: common names, then the weekly:<model> family
WINDOW_LENGTHS = {WINDOW_FIVE_HOUR: timedelta(hours=5), WINDOW_SEVEN_DAY: timedelta(days=7)}
WEEKLY_LENGTH = timedelta(days=7)


def window_length(name: str) -> timedelta | None:
    if name in WINDOW_LENGTHS:
        return WINDOW_LENGTHS[name]
    return WEEKLY_LENGTH if name.startswith(WINDOW_WEEKLY_PREFIX) else None


def pace_check(used_percent: float, resets_at: datetime | None, length: timedelta, margin: float,
               now: datetime) -> tuple[bool, float | None, datetime | None]:
    """(is ahead of pace, allowed percent now, when the elapsed share catches up)
    elapsed share = 1 - time left / window length; ahead = used > elapsed share * 100 + margin"""
    if resets_at is None:
        return False, None, None
    remaining = max(timedelta(0), resets_at - now)
    elapsed_share = min(1.0, max(0.0, 1 - remaining / length))
    allowed = elapsed_share * 100 + margin
    if used_percent <= allowed:
        return False, round(allowed, 1), None
    # Caught up when (1 - left/length) * 100 + margin = used
    catch_up_share = (used_percent - margin) / 100
    catch_up = resets_at - length * (1 - catch_up_share) if catch_up_share < 1 else resets_at
    return True, round(allowed, 1), min(catch_up, resets_at)
