"""At what share of the five_hour window a role hands over: per profile, else handoff_at, else by plan size

A large plan keeps working longer than a small one. A plan that cannot be read counts as small and is said.
"""
from __future__ import annotations

from typing import Optional

PERCENT_FULL = 100
PLAN_LARGE = "large"
PLAN_SMALL = "small"
# Fallbacks when the settings hold no usable number
DEFAULT_LARGE_PERCENT = 95
DEFAULT_SMALL_PERCENT = 90
# The speed only counts above this share: a short burst early in a window is no reason to hand over
SPEED_COUNTS_FROM_PERCENT = 80
# Plan labels (lower case, first word) that are large, per provider; every other readable plan is small
LARGE_PLANS = {"claude": ("max", "team", "enterprise"), "codex": ("pro", "team", "enterprise")}


def plan_size(provider: Optional[str], plan: Optional[str]) -> Optional[str]:
    """large | small for a plan label such as "Max 5x" or "Plus"; None when there is no label"""
    words = str(plan or "").lower().split()
    if not words:
        return None
    return PLAN_LARGE if words[0] in LARGE_PLANS.get(provider or "", ()) else PLAN_SMALL


def point_of(effective, alias: Optional[str], provider: Optional[str], plan: Optional[str]) -> tuple:
    """(percent, note): handoff_at_by_profile.<alias> > handoff_at > handoff_at_by_plan.<size>"""
    by_profile = effective.get("handoff_at_by_profile")
    own = by_profile.get(alias) if isinstance(by_profile, dict) else None
    if _is_point(own):
        return own, None
    fixed = effective.get("handoff_at")
    if _is_point(fixed):
        return fixed, None
    size = plan_size(provider, plan)
    by_plan = effective.get("handoff_at_by_plan")
    by_plan = by_plan if isinstance(by_plan, dict) else {}
    fallback = DEFAULT_LARGE_PERCENT if size == PLAN_LARGE else DEFAULT_SMALL_PERCENT
    value = by_plan.get(size or PLAN_SMALL)
    percent = value if _is_point(value) else fallback
    notes = []
    if fixed is not None:
        notes.append(f"handoff_at '{fixed}' is not a number above 0 and at most {PERCENT_FULL}")
    if own is not None:
        notes.append(f"handoff_at_by_profile for {alias} is not a usable number")
    if size is None and alias:
        notes.append(f"the plan of {alias} cannot be read, so it counts as a small plan")
    return percent, (f"{'; '.join(notes)}: {percent:g}% applies" if notes else None)


def is_due(effective, percent: float, minutes_left: Optional[float], point: float) -> bool:
    """At the point, or so fast that the rest of the window does not cover the next step"""
    if percent >= point:
        return True
    reserve = effective.get("handoff_minutes_left")
    return (_is_number(reserve) and reserve > 0 and minutes_left is not None and percent >= SPEED_COUNTS_FROM_PERCENT
            and minutes_left <= reserve)


def _is_point(value) -> bool:
    return _is_number(value) and 0 < value <= PERCENT_FULL


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
