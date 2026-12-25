"""status and check: read usage now (no cache), localize, apply rules
Every result is a dict for usage_cli.emit (ok, code, summary, next + data).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import config, model_rules, profiles, providers, rules, state, timefmt
from .snapshot import (STATUS_OK, STATUS_PARSE_ERROR, UTC_TIMESTAMP_FORMAT, WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY,
                       WINDOW_WEEKLY_PREFIX, UsageSnapshot)

# Parallel fetches; each provider call is a few HTTP or CLI seconds
MAX_PARALLEL_FETCHES = 6
# Windows shown in the table cell, in this order; the rest stay in the JSON rows
TABLE_WINDOW_ORDER = (WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY)
TABLE_MAX_WINDOWS = 4


class Context:
    def __init__(self, language: str | None):
        self.section = config.load_section()
        self.strings = timefmt.Strings(config.language(language))
        self.zone, self.zone_name = config.timezone_of(self.section)
        self.profiles = profiles.collect(self.section)


# Snapshot reading

def fetch_snapshot(profile: profiles.Profile, section: dict | None = None) -> UsageSnapshot:
    """Shared reading (60 s) > Retry-After hold > live read; transient failures fall back to the last reading (state.py)"""
    provider = providers.get(profile.provider)
    now = timefmt.utc_now()
    if not providers.is_supported(profile.provider):
        return provider.fetch(profile.ref, profile.alias)
    section = config.load_section() if section is None else section
    shared = state.shared(profile.ref, profile.alias, now)
    if shared:
        return shared
    held_until = state.retry_at(profile.ref, now)
    if held_until:
        snapshot = state.held_back(profile.ref, profile.alias, held_until)
    else:
        try:
            snapshot = provider.fetch(profile.ref, profile.alias)
        except Exception as error:  # noqa: BLE001 - one provider's bug must not hide the other profiles
            snapshot = UsageSnapshot(profile.provider, profile.alias, profile.ref.path, status=STATUS_PARSE_ERROR,
                                     hint_code="report_parse", failure_detail=f"{type(error).__name__}")
    return state.record(profile.ref, snapshot, now, config.estimate_rates(section))


def fetch_all(targets: list[profiles.Profile], section: dict | None = None) -> list[UsageSnapshot]:
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_FETCHES) as pool:
        return list(pool.map(lambda profile: fetch_snapshot(profile, section), targets))


def window_label(name: str, fallback: str, strings: timefmt.Strings) -> str:
    if name in (WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY):
        return strings.text(f"window.{name}")
    if name.startswith(WINDOW_WEEKLY_PREFIX):
        return strings.text("window.weekly", name=name[len(WINDOW_WEEKLY_PREFIX):])
    return fallback or name


def snapshot_view(snapshot: UsageSnapshot, profile: profiles.Profile, context: Context, now: datetime) -> dict:
    """Snapshot dict + localized labels, local reset times and the hint sentence"""
    strings = context.strings
    if snapshot.hint_code:
        snapshot.error_hint = strings.text(f"hints.{snapshot.hint_code}", **snapshot.hint_params)
    view = snapshot.to_dict()
    view.update({"default_alias": profile.ref.default_alias, "provider_label": providers.get(profile.provider).LABEL,
                 "status_text": strings.text(f"status.{snapshot.status}"),
                 "plan_text": snapshot.plan or strings.text("table.unknown")})
    view["windows"] = [{**window.to_dict(), "label": window_label(window.name, window.label, strings),
                        **timefmt.reset_fields(window.resets_at, now, context.zone, strings)}
                       for window in snapshot.windows]
    if snapshot.retry_at:
        view["retry_after_local"] = timefmt.local_text(snapshot.retry_at, context.zone, strings)
    if snapshot.is_stale:
        age_seconds = (now - snapshot.fetched_at).total_seconds()
        view["age"] = strings.text("stale.age", duration=timefmt.duration_text(age_seconds, strings))
        estimates = ", ".join(f"{window_label(window.name, window.label, strings)} "
                              f"{window.estimate['last_used_percent']:g}% > ~{window.used_percent:g}%"
                              for window in snapshot.windows[:2] if window.estimate and window.estimate["last_used_percent"] is not None)
        view["stale_text"] = strings.text("stale.note", age=view["age"], estimates=estimates,
                                          error=strings.text(f"status.{snapshot.stale_error}"))
        view["status_text"] = f"{view['status_text']} ({view['stale_text']})"
    return view


def _table_cell(view: dict) -> str:
    if view["status"] != STATUS_OK:
        return view["status_text"]
    ordered = sorted(view["windows"], key=lambda window: (
        TABLE_WINDOW_ORDER.index(window["name"]) if window["name"] in TABLE_WINDOW_ORDER else len(TABLE_WINDOW_ORDER)))
    cells = [f"{window['label']} {window['used_percent']:g}%" + (f" ({window['resets_label']})" if window["resets_label"] else "")
             for window in ordered[:TABLE_MAX_WINDOWS] if window["used_percent"] is not None]
    return " · ".join(cells) or view["status_text"]


def table_markdown(views: list[dict], strings: timefmt.Strings) -> str:
    header = [strings.text(f"table.{key}") for key in ("provider", "profile", "plan", "status", "windows")]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for view in views:
        lines.append(f"| {view['provider_label']} | {view['profile_alias']} | {view['plan_text']} | "
                     f"{view['status_text']} | {_table_cell(view)} |")
    return "\n".join(lines)


# status

def cmd_status(args) -> dict:
    context = Context(args.lang)
    targets = context.profiles
    if args.provider:
        targets = [item for item in targets if item.provider == args.provider]
    if args.profile:
        found = [profiles.find(context.profiles, name) for name in args.profile]
        missing = [name for name, item in zip(args.profile, found) if item is None]
        if missing:
            return profile_not_found(missing, context)
        targets = found
    now = timefmt.utc_now()
    views = [snapshot_view(snapshot, profile, context, now) for profile, snapshot in zip(targets, fetch_all(targets, context.section))]
    readable = sum(1 for view in views if view["status"] == STATUS_OK)
    return {"timezone": context.zone_name, "rows": views, "table_markdown": table_markdown(views, context.strings),
            "summary": f"{readable}/{len(views)} profiles read",
            "next": "show table_markdown to the user; check --profile <alias> before handing work to a profile"}


# check

def resolve_target(args, context: Context) -> tuple[profiles.Profile | None, dict]:
    if args.agent:
        profile, via = profiles.find_agent(context.profiles, context.section, args.agent)
        return profile, {"agent": args.agent, "resolved_by": via}
    return profiles.find(context.profiles, args.profile), {}


def model_block_result(profile: profiles.Profile, block: dict, context: Context, now: datetime,
                       model: str | None) -> dict:
    """Build a standard check stop answer when model_rules blocks (profile, model) — zero usage API calls"""
    strings = context.strings
    rule_view = block["rule"]
    text = model_rules.model_rule_text(rule_view, strings)
    free_at = block.get("free_at")
    free_local = timefmt.local_text(free_at, context.zone, strings)
    if block["kind"] == model_rules.KIND_MODEL_DENY:
        summary = strings.text("check.stop_model_deny", profile=profile.alias, model=model or "", rule=text)
    else:
        allowed = ", ".join(block.get("allowed_profiles") or [])
        summary = strings.text("check.stop_model_only", profile=profile.alias, model=model or "",
                               profiles=allowed, rule=text)
    if free_local:
        summary = f"{summary} {strings.text('check.free_at', when=free_local)}"
    fact = {"kind": block["kind"], "window": None, "scope": "model", "used_percent": None, "cap": None,
            "resets_at_local": None, "resets_in": None, "rule": rule_view, "rule_text": text,
            "allowed_profiles": block.get("allowed_profiles") or [],
            "free_at_local": free_local}
    return {"code": "stop", "summary": summary, "profile": profile.alias, "provider": profile.provider,
            "verdict": "stop", "action": "stop", "reason": block["kind"],
            "blocking": [fact], "ignored": [], "warnings": [], "missing_windows": [],
            "model": model, "extra_usage_enabled": False, "applied_rules": [rule_view],
            "headroom_percent": None,
            "free_at": free_at.strftime(UTC_TIMESTAMP_FORMAT) if free_at else None,
            "free_at_local": free_local, "evaluated_at_local": timefmt.local_text(now, context.zone, strings),
            "stale": False, "age": None, "stale_error": None, "retry_after": None, "retry_after_local": None,
            "usage": None, "next": strings.text("check.next_stop", action="stop")}


def cmd_check(args) -> dict:
    context = Context(args.lang)
    now = _check_time(args.at)
    m_rules = config.model_rules(context.section)
    if args.all:
        targets = [item for item in context.profiles if providers.is_supported(item.provider)]
        blocked_map: dict[int, dict] = {}
        allowed_idx: list[int] = []
        for idx, profile in enumerate(targets):
            block = model_rules.check_model_access(
                args.model, profile.alias, profile.ref.default_alias, profile.provider, m_rules, now, context.zone)
            if block:
                blocked_map[idx] = model_block_result(profile, block, context, now, args.model)
            else:
                allowed_idx.append(idx)
        snapshots = fetch_all([targets[idx] for idx in allowed_idx], context.section) if allowed_idx else []
        snap_by_idx = dict(zip(allowed_idx, snapshots))
        results = [blocked_map[idx] if idx in blocked_map
                   else check_one(targets[idx], snap_by_idx[idx], context, now, args.model)
                   for idx in range(len(targets))]
        go = [item["profile"] for item in results if item["verdict"] == "go"]
        return {"results": results, "summary": f"go: {', '.join(go) or '-'}",
                "next": "pick a go profile with the most headroom_percent"}
    profile, via = resolve_target(args, context)
    if profile is None:
        return {**profile_not_found([args.agent or args.profile], context), **via}
    block = model_rules.check_model_access(
        args.model, profile.alias, profile.ref.default_alias, profile.provider, m_rules, now, context.zone)
    if block:
        return {**model_block_result(profile, block, context, now, args.model), **via}
    result = check_one(profile, fetch_snapshot(profile, context.section), context, now, args.model)
    return {**result, **via}

def _check_time(at_text: str | None) -> datetime:
    if not at_text:
        return timefmt.utc_now()
    moment = datetime.fromisoformat(at_text.replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.astimezone()).astimezone(timezone.utc)


def check_one(profile: profiles.Profile, snapshot: UsageSnapshot, context: Context, now: datetime,
              model: str | None = None) -> dict:
    block = model_rules.check_model_access(
        model, profile.alias, profile.ref.default_alias, profile.provider,
        config.model_rules(context.section), now, context.zone)
    if block:
        return model_block_result(profile, block, context, now, model)
    strings = context.strings
    view = snapshot_view(snapshot, profile, context, now)
    verdict = rules.evaluate(snapshot, config.rules(context.section), profile.ref.default_alias, now, context.zone,
                             config.reset_soon_minutes(context.section), config.on_unknown(context.section), model,
                             config.on_lookup_error(context.section), config.reset_soon_by_window(context.section))
    blocking = [_fact_view(item, now, context) for item in verdict["blocking"]]
    ignored = [_fact_view(item, now, context) for item in verdict["ignored"]]
    warnings = [_fact_view(item, now, context) for item in verdict["warnings"]]
    free_local = timefmt.local_text(verdict["free_at"], context.zone, strings)
    summary = _check_summary(profile.alias, verdict, view, blocking, ignored, free_local, strings)
    notes = [strings.text("check.warning", window=window_label(item["window"], item["window"], strings),
                          used=f"{item['used_percent']:g}", when=item["resets_at_local"] or "-") for item in warnings]
    if verdict["extra_usage_enabled"]:
        notes.append(strings.text("check.extra_usage_on"))
    if snapshot.is_stale:
        notes.append(f"({view['stale_text']})")
        if verdict["verdict"] == "stop":
            notes.append(strings.text("check.estimated_stop", when=view.get("retry_after_local") or "-"))
    summary = " ".join([summary, *notes])
    next_key = {"go": "next_go", "stop": "next_stop"}.get(verdict["verdict"], "next_unknown")
    return {"code": verdict["verdict"], "summary": summary, "profile": profile.alias, "provider": profile.provider,
            "verdict": verdict["verdict"], "action": verdict["action"], "reason": verdict["reason"],
            "blocking": blocking, "ignored": ignored, "warnings": warnings, "missing_windows": verdict["missing"],
            "model": model, "extra_usage_enabled": verdict["extra_usage_enabled"],
            "applied_rules": verdict["applied_rules"], "headroom_percent": verdict.get("headroom_percent"),
            "headroom_window": verdict.get("headroom_window"),
            "cap_schedule": {WINDOW_FIVE_HOUR: rules.cap_schedule(
                config.rules(context.section), snapshot, profile.ref.default_alias, WINDOW_FIVE_HOUR, now, context.zone,
                timedelta(minutes=config.reset_soon_by_window(context.section).get(
                    WINDOW_FIVE_HOUR, config.reset_soon_minutes(context.section))))},
            "free_at": verdict["free_at"].strftime(UTC_TIMESTAMP_FORMAT) if verdict["free_at"] else None,
            "free_at_local": free_local, "evaluated_at_local": timefmt.local_text(now, context.zone, strings),
            "stale": snapshot.is_stale, "age": view.get("age"), "stale_error": snapshot.stale_error,
            "retry_after": view["retry_after"], "retry_after_local": view.get("retry_after_local"),
            "usage": {key: view[key] for key in ("status", "status_text", "plan", "windows", "error_hint", "failure_detail")},
            "next": strings.text(f"check.{next_key}", action=verdict["action"])}


def _fact_view(item: dict, now: datetime, context: Context) -> dict:
    fields = timefmt.reset_fields(item.get("resets_at"), now, context.zone, context.strings)
    view = {"kind": item["kind"], "window": item["window"], "scope": item.get("scope"),
            "used_percent": item["used_percent"], "cap": item["cap"],
            "resets_at_local": fields["resets_at_local"], "resets_in": fields["resets_in"]}
    if "why" in item:
        view["why"] = item["why"]
    if "rule" in item:
        view.update(rule=item["rule"], rule_text=rule_text(item["rule"], context.strings))
    if item.get("free_at"):
        view["free_at_local"] = timefmt.local_text(item["free_at"], context.zone, context.strings)
    return view


def rule_text(rule: dict, strings: timefmt.Strings, now: datetime | None = None, zone=None) -> str:
    """Rule in words; with now and zone, a rule past its until day reads as expired"""
    days = rule.get("days")
    if not days or len(days) == 7:
        days_text = strings.text("days.all")
    elif days == list(rules.WEEKDAYS[:5]):
        days_text = strings.text("days.weekdays")
    elif days == list(rules.WEEKDAYS[5:]):
        days_text = strings.text("days.weekend")
    else:
        names = strings.list("weekdays")
        days_text = ",".join(names[rules.WEEKDAYS.index(day)] for day in days)
    span = strings.text("rule.span", **{"from": rule["from"], "to": rule["to"]}) if rule.get("from") else ""
    window = window_label(rule["window"], rule["window"], strings)
    if rules.is_pace_rule(rule):
        text = strings.text("rule.pace_text", days=days_text, span=span, window=window, margin=rule["margin"])
    else:
        text = strings.text("rule.text", days=days_text, span=span, window=window, cap=rule["cap"])
    if rule.get("exempt_on_reset_day"):
        text += " " + strings.text("rule.reset_day_suffix")
    if rule.get("keep_near_reset"):
        text += " " + strings.text("rule.keep_suffix")
    ends = rule.get("until") or (rules.parse_until_at(rule.get("until_at")).astimezone(zone).strftime("%Y-%m-%d %H:%M")
                                 if rule.get("until_at") and zone else rule.get("until_at"))
    if ends:
        is_expired = now is not None and zone is not None and rules.is_expired(rule, now, zone)
        text += " " + strings.text("rule.expired_suffix" if is_expired else "rule.until_suffix", date=ends)
    return " ".join(text.split())


def _check_summary(alias, verdict, view, blocking, ignored, free_local, strings) -> str:
    if verdict["verdict"] == "go":
        room = verdict.get("headroom_percent")
        tightest = verdict.get("headroom_window")
        headroom = (strings.text("check.headroom", room=f"{room:g}", window=window_label(tightest, tightest, strings))
                    if room is not None else "")
        parts = [strings.text("check.go", profile=alias, headroom=headroom).strip()]
    elif verdict["verdict"] == "stop":
        first = max(blocking, key=lambda item: item.get("free_at_local") or "")
        if first["kind"] == "rule":
            parts = [strings.text("check.stop_rule", profile=alias, rule=first["rule_text"], used=f"{first['used_percent']:g}")]
        elif first["kind"] == "pace":
            parts = [strings.text("check.stop_pace", profile=alias, rule=first["rule_text"],
                                  used=f"{first['used_percent']:g}", allowed=f"{first['cap']:g}")]
        else:
            parts = [strings.text("check.stop_real", profile=alias,
                                  window=window_label(first["window"], first["window"], strings),
                                  used=f"{first['used_percent']:g}")]
        if free_local:
            parts.append(strings.text("check.free_at", when=free_local))
    elif verdict["reason"] == "renews_on_start":
        parts = [strings.text("check.renews_on_start", profile=alias)]
    elif verdict["reason"] == "window_missing":
        parts = [strings.text("check.unknown_window", profile=alias, window=verdict["missing"][0]["window"],
                              action=verdict["action"])]
    else:
        parts = [strings.text("check.unknown_status", profile=alias, status=view["status_text"], action=verdict["action"])]
        if view.get("error_hint"):
            parts.append(view["error_hint"])
    parts += [strings.text("check.ignored", window=window_label(item["window"], item["window"], strings),
                           duration=item["resets_in"]) for item in ignored]
    return " ".join(part for part in parts if part)


def profile_not_found(names: list[str], context: Context) -> dict:
    known = sorted({item.alias for item in context.profiles})
    return {"ok": False, "code": "profile_not_found", "summary": f"no profile named {', '.join(map(str, names))}",
            "known_profiles": known, "next": "profiles list, then use an alias from known_profiles (or agent-map set)"}
