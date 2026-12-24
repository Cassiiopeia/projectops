"""Rule engine: snapshot + rules + now > go / stop / unknown (order and fields: references/rules.md)
Rules: {target, days?, from?, to?, until?, until_at?, window, cap} or {target, ..., window, pace: true, margin}; no days/from/to = always
until (YYYY-MM-DD) = last local day the rule applies; until_at (UTC ISO) = the moment it ends; after either it is expired and ignored
keep_near_reset: the rule holds inside the reset-soon minutes too
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, tzinfo

from .pace import WEEKLY_LENGTH, pace_check, window_length
from .snapshot import STATUS_NETWORK, STATUS_OK, STATUS_RATE_LIMITED, STATUS_RENEWS_ON_START, STATUS_SERVER, UsageSnapshot, Window

# Endpoint trouble, not the account: answered by on_lookup_error instead of on_unknown
LOOKUP_ERROR_STATUSES = (STATUS_RATE_LIMITED, STATUS_SERVER, STATUS_NETWORK)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_GROUPS = {"weekdays": WEEKDAYS[:5], "weekday": WEEKDAYS[:5], "weekend": WEEKDAYS[5:], "weekends": WEEKDAYS[5:],
              "everyday": WEEKDAYS, "daily": WEEKDAYS, "all": WEEKDAYS, "*": WEEKDAYS}
TIME_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})$")
MINUTES_PER_DAY = 1440
PROVIDER_TARGET_PREFIX = "provider:"
ANY_TARGET = "*"
# Specificity: alias rule beats provider rule beats catch-all
SPECIFICITY_ALIAS, SPECIFICITY_PROVIDER, SPECIFICITY_ANY = 3, 2, 1
FULL_LIMIT_PERCENT = 100.0
DEFAULT_PACE_MARGIN = 10
DEFAULT_WEEKLY_CAP = 90
# Step of cap_schedule: how finely a cap that changes by clock is found
CAP_SCHEDULE_STEP = timedelta(minutes=5)


class RuleError(ValueError):
    pass


# Rule input

def parse_days(text) -> list[str] | None:
    """"mon-fri", "weekdays", "weekend", "mon,wed,fri" or a list > ordered day codes; empty > None (every day)"""
    if text in (None, "", []):
        return None
    items = text if isinstance(text, list) else re.split(r"[,\s]+", str(text).strip().lower())
    days: set[str] = set()
    for item in (str(raw).strip().lower() for raw in items):
        if not item:
            continue
        if item in DAY_GROUPS:
            days.update(DAY_GROUPS[item])
        elif "-" in item:
            first, _, last = item.partition("-")
            if first[:3] not in WEEKDAYS or last[:3] not in WEEKDAYS:
                raise RuleError(f"bad day range: {item}")
            start, end = WEEKDAYS.index(first[:3]), WEEKDAYS.index(last[:3])
            days.update(WEEKDAYS[(start + offset) % 7] for offset in range((end - start) % 7 + 1))
        elif item[:3] in WEEKDAYS:
            days.add(item[:3])
        else:
            raise RuleError(f"unknown day: {item}")
    return [day for day in WEEKDAYS if day in days]


def parse_clock(text) -> int | None:
    """"09:00" > minutes after midnight; "24:00" allowed as an end"""
    if text in (None, ""):
        return None
    match = TIME_PATTERN.match(str(text).strip())
    if not match or int(match.group(1)) > 24 or int(match.group(2)) > 59 or (int(match.group(1)) == 24 and int(match.group(2))):
        raise RuleError(f"bad time (HH:MM): {text}")
    return int(match.group(1)) * 60 + int(match.group(2))


def parse_until(text) -> date | None:
    """"2026-12-20" > that date (the last day the rule applies); empty > None (no end)"""
    if text in (None, ""):
        return None
    try:
        return date.fromisoformat(str(text).strip())
    except ValueError as error:
        raise RuleError(f"bad date (YYYY-MM-DD): {text}") from error


def normalize_rule(raw: dict) -> dict:
    """Validated rule in stored form (days list, HH:MM text, numeric cap or pace margin)"""
    target = str(raw.get("target") or "").strip()
    window = str(raw.get("window") or "").strip().lower()
    if not target or not window:
        raise RuleError("target and window are required")
    is_pace = raw.get("pace") is True
    if is_pace and window_length(window) is None:
        raise RuleError(f"pace needs a window of known length (five_hour, seven_day, weekly:<model>), not {window}")
    limit_key, limit_raw = ("margin", raw.get("margin", DEFAULT_PACE_MARGIN)) if is_pace else ("cap", raw.get("cap"))
    try:
        limit = float(limit_raw)
    except (TypeError, ValueError) as error:
        raise RuleError(f"{limit_key} must be a number (percent)") from error
    if not (0 <= limit < 100 if is_pace else 0 < limit <= 100):
        raise RuleError(f"{limit_key} must be between 0 and 100")
    start, end = parse_clock(raw.get("from")), parse_clock(raw.get("to"))
    if (start is None) != (end is None):
        raise RuleError("from and to go together")
    rule = {"target": target}
    days = parse_days(raw.get("days"))
    if days and len(days) < 7:
        rule["days"] = days
    if start is not None and start != end:
        rule["from"], rule["to"] = _clock_text(start), _clock_text(end)
    until = parse_until(raw.get("until"))
    if until is not None:
        rule["until"] = until.isoformat()
    rule["window"] = window
    if is_pace:
        rule["pace"] = True
    rule[limit_key] = int(limit) if limit.is_integer() else limit
    until_at = parse_until_at(raw.get("until_at"))
    if until_at is not None:
        rule["until_at"] = until_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    for flag in ("exempt_on_reset_day", "keep_near_reset"):
        if raw.get(flag) is True:
            rule[flag] = True
    return rule


def parse_until_at(text) -> datetime | None:
    """"2026-12-25T00:20:00Z" > that moment; empty > None"""
    if text in (None, ""):
        return None
    try:
        moment = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise RuleError(f"bad time (ISO 8601): {text}") from error
    if moment.tzinfo is None:
        raise RuleError(f"the time needs a time zone: {text}")
    return moment


def is_pace_rule(rule: dict) -> bool:
    return rule.get("pace") is True


def _rule_limit(rule: dict) -> float:
    return float(rule["margin"] if is_pace_rule(rule) else rule["cap"])


def _clock_text(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# Matching

def specificity(rule: dict, alias: str, default_alias: str, provider: str) -> int:
    """How closely the rule targets this profile; 0 = not this profile"""
    target = rule.get("target")
    if target in (alias, default_alias):
        return SPECIFICITY_ALIAS
    if target == f"{PROVIDER_TARGET_PREFIX}{provider}":
        return SPECIFICITY_PROVIDER
    return SPECIFICITY_ANY if target == ANY_TARGET else 0


def is_expired(rule: dict, now: datetime, zone: tzinfo) -> bool:
    """Past the rule's until_at moment, or its until day in the configured zone"""
    until_at = parse_until_at(rule.get("until_at"))
    if until_at is not None and now >= until_at:
        return True
    until = parse_until(rule.get("until"))
    return until is not None and now.astimezone(zone).date() > until


def active_until(rule: dict, now: datetime, zone: tzinfo) -> tuple[bool, datetime | None]:
    """(is the rule in force at now, when it stops being in force; None = no end)"""
    if is_expired(rule, now, zone):
        return False, None
    is_active, ends = _active_span(rule, now, zone)
    until = parse_until(rule.get("until"))
    expiries = [moment for moment in (
        parse_until_at(rule.get("until_at")),
        datetime.combine(until + timedelta(days=1), time(0), tzinfo=zone) if until else None) if moment]
    return is_active, min([*expiries, *([ends] if ends else [])], default=None) if is_active else None


def _active_span(rule: dict, now: datetime, zone: tzinfo) -> tuple[bool, datetime | None]:
    """active_until by days and clock span alone"""
    local = now.astimezone(zone)
    days = rule.get("days") or list(WEEKDAYS)
    start, end = parse_clock(rule.get("from")), parse_clock(rule.get("to"))
    today, yesterday = WEEKDAYS[local.weekday()], WEEKDAYS[(local.weekday() - 1) % 7]
    minute = local.hour * 60 + local.minute
    if start is None:
        if today not in days:
            return False, None
        if len(days) == 7:
            return True, None
        return True, _day_run_end(local, days, zone)
    if start < end:
        is_active = today in days and start <= minute < end
        return is_active, _at(local, 0, end, zone) if is_active else None
    # Overnight window: from today's start to tomorrow's end
    if today in days and minute >= start:
        return True, _at(local, 1, end, zone)
    if yesterday in days and minute < end:
        return True, _at(local, 0, end, zone)
    return False, None


def _at(local: datetime, day_offset: int, minutes: int, zone: tzinfo) -> datetime:
    day = local.date() + timedelta(days=day_offset + minutes // MINUTES_PER_DAY)
    clock = time((minutes % MINUTES_PER_DAY) // 60, minutes % 60)
    return datetime.combine(day, clock, tzinfo=zone)


def _day_run_end(local: datetime, days: list[str], zone: tzinfo) -> datetime:
    """Midnight after the last listed day in the run that contains today"""
    offset = 1
    while offset < 7 and WEEKDAYS[(local.weekday() + offset) % 7] in days:
        offset += 1
    return _at(local, offset, 0, zone)


def select_rules(rules: list[dict], alias: str, default_alias: str, provider: str, now: datetime,
                 zone: tzinfo) -> list[dict]:
    """Rules in force now, one per window and kind (cap / pace): most specific target, then lowest cap or margin"""
    chosen: dict[tuple, dict] = {}
    for index, rule in enumerate(rules):
        rank = specificity(rule, alias, default_alias, provider)
        is_active, until = active_until(rule, now, zone) if rank else (False, None)
        if not is_active:
            continue
        candidate = {**rule, "index": index, "specificity": rank, "active_until": until}
        key = (rule["window"], is_pace_rule(rule))
        current = chosen.get(key)
        if current is None or (rank, -_rule_limit(rule)) > (current["specificity"], -_rule_limit(current)):
            chosen[key] = candidate
    return list(chosen.values())


# Verdict

def is_model_window(window: Window, model: str | None) -> bool:
    """--model fable > weekly:fable; --model gemini > Antigravity gemini pools (name or label contains the model)"""
    wanted = _squash(model)
    return bool(wanted) and (wanted in _squash(window.name) or wanted in _squash(window.label))


def _squash(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def real_limits(snapshot: UsageSnapshot, model: str | None) -> tuple[list[dict], list[dict]]:
    """(blocking, warnings) at 100%: profile-wide windows block; a model / pool window blocks only for --model,
    or when the provider has no profile-wide window and every window is spent"""
    blocking, warnings = [], []
    full = [window for window in snapshot.windows
            if window.used_percent is not None and window.used_percent >= FULL_LIMIT_PERCENT]
    has_account_window = any(window.is_account_wide for window in snapshot.windows)
    is_everything_spent = bool(snapshot.windows) and len(full) == len(snapshot.windows)
    for window in full:
        fact = {"window": window.name, "used_percent": window.used_percent, "cap": FULL_LIMIT_PERCENT,
                "resets_at": window.resets_at, "free_at": window.resets_at, "scope": window.scope}
        if window.is_account_wide:
            blocking.append({**fact, "kind": "real_limit"})
        elif is_model_window(window, model):
            blocking.append({**fact, "kind": "model_limit"})
        elif not has_account_window and is_everything_spent:
            blocking.append({**fact, "kind": "all_pools_spent"})
        else:
            warnings.append({**fact, "kind": "model_or_pool_full"})
    return blocking, warnings


def evaluate(snapshot: UsageSnapshot, rules: list[dict], default_alias: str, now: datetime, zone: tzinfo,
             reset_soon_minutes: int, on_unknown: str, model: str | None = None, on_lookup_error: str = "go",
             reset_soon_by_window: dict[str, int] | None = None) -> dict:
    """Facts for the check answer; times stay datetimes (UTC) for the caller to localize"""
    extra = snapshot.extra_usage or {}
    common = {"extra_usage_enabled": extra.get("is_enabled") is True}
    if snapshot.status in LOOKUP_ERROR_STATUSES:
        return {**common, "verdict": "unknown", "action": on_lookup_error, "reason": "lookup_error", "blocking": [],
                "ignored": [], "missing": [], "warnings": [], "applied_rules": [], "free_at": snapshot.retry_at}
    # Signed in but never read: starting work there is what renews the sign-in, so on_unknown does not apply
    if snapshot.status == STATUS_RENEWS_ON_START:
        return {**common, "verdict": "unknown", "action": "go", "reason": STATUS_RENEWS_ON_START, "blocking": [],
                "ignored": [], "missing": [], "warnings": [], "applied_rules": [], "free_at": None}
    if snapshot.status != STATUS_OK:
        return {**common, "verdict": "unknown", "action": on_unknown, "reason": "usage_unreadable", "blocking": [],
                "ignored": [], "missing": [], "warnings": [], "applied_rules": [], "free_at": snapshot.retry_at}
    blocking, warnings = real_limits(snapshot, model)
    ignored, missing = [], []
    applied = select_rules(rules, snapshot.profile_alias, default_alias, snapshot.provider, now, zone)
    soon_by_window = reset_soon_by_window or {}
    for rule in applied:
        window = snapshot.window(rule["window"])
        if window is None or window.used_percent is None:
            missing.append({"window": rule["window"], "rule_index": rule["index"]})
            continue
        fact = {"kind": "pace" if is_pace_rule(rule) else "rule", "window": window.name,
                "used_percent": window.used_percent, "cap": rule.get("cap"), "resets_at": window.resets_at,
                "rule_index": rule["index"], "rule": _rule_view(rule)}
        soon = timedelta(minutes=soon_by_window.get(window.name.lower(), reset_soon_minutes))
        if _is_reset_soon(rule, window.resets_at, now, soon):
            ignored.append({**fact, "why": "reset_soon"})
            continue
        if _is_reset_day_exempt(rule, window.resets_at, now, zone):
            ignored.append({**fact, "why": "reset_day"})
            continue
        if is_pace_rule(rule):
            # Nothing spent and no reset time yet: the window has not started, so it cannot be ahead of pace
            if window.resets_at is None and window.used_percent == 0:
                continue
            is_ahead, allowed, catch_up = pace_check(window.used_percent, window.resets_at,
                                                     window_length(window.name) or WEEKLY_LENGTH, float(rule["margin"]), now)
            if window.resets_at is None:
                missing.append({"window": rule["window"], "rule_index": rule["index"]})
            elif is_ahead:
                ends = [moment for moment in (catch_up, rule["active_until"]) if moment]
                blocking.append({**fact, "cap": allowed, "free_at": min(ends) if ends else None})
        elif window.used_percent >= float(rule["cap"]):
            ends = [moment for moment in (window.resets_at, rule["active_until"]) if moment]
            blocking.append({**fact, "free_at": min(ends) if ends else None})
    if blocking:
        frees = [item["free_at"] for item in blocking]
        free_at = None if any(moment is None for moment in frees) else max(frees)
        return {**common, "verdict": "stop", "action": "stop", "reason": "blocked", "blocking": blocking,
                "ignored": ignored, "missing": missing, "warnings": warnings,
                "applied_rules": [_rule_view(rule) for rule in applied], "free_at": free_at}
    if missing:
        return {**common, "verdict": "unknown", "action": on_unknown, "reason": "window_missing", "blocking": [],
                "ignored": ignored, "missing": missing, "warnings": warnings,
                "applied_rules": [_rule_view(rule) for rule in applied], "free_at": None}
    ignored_indexes = {item["rule_index"] for item in ignored}
    return {**common, "verdict": "go", "action": "go", "reason": "clear", "blocking": [], "ignored": ignored,
            "missing": [], "warnings": warnings, "applied_rules": [_rule_view(rule) for rule in applied],
            "free_at": None, **_headroom(snapshot, [rule for rule in applied if rule["index"] not in ignored_indexes], model)}


def _is_reset_soon(rule: dict, resets_at: datetime | None, at: datetime, soon: timedelta) -> bool:
    return not rule.get("keep_near_reset") and bool(resets_at) and timedelta(0) < resets_at - at <= soon


def _is_reset_day_exempt(rule: dict, resets_at: datetime | None, at: datetime, zone: tzinfo) -> bool:
    return bool(rule.get("exempt_on_reset_day") and resets_at and resets_at > at
                and resets_at.astimezone(zone).date() == at.astimezone(zone).date())


def cap_schedule(rules: list[dict], snapshot: UsageSnapshot, default_alias: str, window_name: str, now: datetime,
                 zone: tzinfo, soon: timedelta) -> list:
    """[[minutes from now, cap]] of one window up to its reset: a new row where the cap rules in force change the cap
    Pace rules move with the usage itself and are left out; 100 = no cap rule in force
    """
    window = snapshot.window(window_name)
    if window is None or window.resets_at is None:
        return []
    schedule: list = []
    moment = now
    while moment < window.resets_at:
        caps = [float(rule["cap"]) for rule in select_rules(rules, snapshot.profile_alias, default_alias,
                                                            snapshot.provider, moment, zone)
                if rule["window"] == window_name and not is_pace_rule(rule)
                and not _is_reset_soon(rule, window.resets_at, moment, soon)
                and not _is_reset_day_exempt(rule, window.resets_at, moment, zone)]
        cap = min(caps, default=FULL_LIMIT_PERCENT)
        if not schedule or schedule[-1][1] != cap:
            schedule.append([round((moment - now).total_seconds() / 60), cap])
        moment += CAP_SCHEDULE_STEP
    return schedule


def _rule_view(rule: dict) -> dict:
    return {key: rule[key] for key in ("index", "target", "days", "from", "to", "until", "until_at", "window", "cap",
                                       "pace", "margin", "exempt_on_reset_day", "keep_near_reset")
            if key in rule}


def _headroom(snapshot: UsageSnapshot, applied: list[dict], model: str | None) -> dict:
    """Smallest room left over ruled, profile-wide and --model windows (cap - used, else 100 - used) and the window that has it"""
    caps = {rule["window"]: float(rule["cap"]) for rule in applied if not is_pace_rule(rule)}
    rooms = [(caps.get(window.name, FULL_LIMIT_PERCENT) - window.used_percent, window.name)
             for window in snapshot.windows if window.used_percent is not None
             and (window.name in caps or window.is_account_wide or is_model_window(window, model))]
    if not rooms:
        return {"headroom_percent": None, "headroom_window": None}
    room, name = min(rooms)
    return {"headroom_percent": round(room, 1), "headroom_window": name}
