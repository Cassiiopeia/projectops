"""Model policy rules: only / deny / prefer with optional weekday and clock windows.
Reuses rules.py time-window helpers so model rules share identical timezone and overnight behavior.
"""
from __future__ import annotations

import fnmatch
import re
from datetime import datetime, tzinfo

from . import rules, timefmt

MODEL_ACTIONS = ("only", "deny", "prefer")
KIND_MODEL_DENY = "model_deny"
KIND_MODEL_ONLY = "model_only"


def _squash_glob(text: str) -> str:
    """Keep alphanumerics plus glob wildcards (*, ?) so opus-5.5* matches opus5.5"""
    return re.sub(r"[^a-z0-9*?]", "", str(text or "").lower())


def parse_profiles(value) -> list[str]:
    """Comma-separated string or list > deduplicated profile target list preserving order"""
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    elif isinstance(value, list):
        items = [str(part).strip() for part in value]
    else:
        items = []
    seen: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def normalize_model_rule(raw: dict) -> dict:
    """Validated model rule in stored form ({action, model, profiles, days?, from?, to?})"""
    action = str(raw.get("action") or "").strip().lower()
    if action not in MODEL_ACTIONS:
        raise rules.RuleError(f"action must be one of {', '.join(MODEL_ACTIONS)}")
    model = str(raw.get("model") or "").strip()
    if not model:
        raise rules.RuleError("model pattern is required")
    targets = parse_profiles(raw.get("profiles"))
    if not targets:
        raise rules.RuleError("at least one profile is required")
    start, end = rules.parse_clock(raw.get("from")), rules.parse_clock(raw.get("to"))
    if (start is None) != (end is None):
        raise rules.RuleError("from and to go together")
    rule: dict = {"action": action, "model": model, "profiles": targets}
    days = rules.parse_days(raw.get("days"))
    if days and len(days) < 7:
        rule["days"] = days
    if start is not None and start != end:
        rule["from"], rule["to"] = rules._clock_text(start), rules._clock_text(end)
    return rule


def matches_model(pattern: str, model: str | None) -> bool:
    """Glob (*, ?) matches normalized or squashed model; bare pattern matches squashed substring"""
    if not pattern or not model:
        return False
    pat_low, mod_low = str(pattern).strip().lower(), str(model).strip().lower()
    if not pat_low or not mod_low:
        return False
    if "*" in pat_low or "?" in pat_low:
        if fnmatch.fnmatchcase(mod_low, pat_low):
            return True
        return fnmatch.fnmatchcase(rules._squash(mod_low), _squash_glob(pat_low))
    return rules._squash(pat_low) in rules._squash(mod_low)


def pattern_specificity(pattern: str, model: str) -> tuple[int, int]:
    """Higher tuple wins: exact squashed (3) > non-leading glob (2) > family substring or leading glob (1)"""
    pat_low = str(pattern).strip().lower()
    has_wild = "*" in pat_low or "?" in pat_low
    if not has_wild and rules._squash(pat_low) == rules._squash(model):
        return (3, len(pat_low))
    if has_wild and not pat_low.startswith(("*", "?")):
        return (2, len(pat_low))
    return (1, len(pat_low))


def target_matches_profile(target: str, alias: str, default_alias: str, provider: str) -> bool:
    return rules.specificity({"target": target}, alias, default_alias, provider) > 0


def _valid_entry(raw) -> tuple[str, str, list[str]] | None:
    if not isinstance(raw, dict):
        return None
    action = str(raw.get("action") or "").strip().lower()
    model = str(raw.get("model") or "").strip()
    targets = parse_profiles(raw.get("profiles"))
    if action not in MODEL_ACTIONS or not model or not targets:
        return None
    return action, model, targets


def _later_end(first: datetime | None, second: datetime | None) -> datetime | None:
    """Latest block end time; None means permanent (always later than any bounded time)"""
    if first is None or second is None:
        return None
    return max(first, second)


def check_model_access(model: str | None, alias: str, default_alias: str, provider: str,
                       rules_list: list[dict], now: datetime, zone: tzinfo) -> dict | None:
    """None when model is allowed on this profile at now; else {kind, rule, free_at, allowed_profiles}"""
    if not model or not isinstance(rules_list, list):
        return None
    active_denies: list[tuple[dict, datetime | None]] = []
    active_only: list[tuple[tuple[int, int], dict, list[str], datetime | None]] = []
    for index, raw in enumerate(rules_list):
        parsed = _valid_entry(raw)
        if not parsed:
            continue
        action, pattern, targets = parsed
        if action not in ("deny", "only") or not matches_model(pattern, model):
            continue
        try:
            is_active, until = rules.active_until(raw, now, zone)
        except rules.RuleError:
            continue
        if not is_active:
            continue
        view = {**raw, "index": index, "action": action, "model": pattern, "profiles": targets}
        if action == "deny" and any(target_matches_profile(t, alias, default_alias, provider) for t in targets):
            active_denies.append((view, until))
        elif action == "only":
            active_only.append((pattern_specificity(pattern, model), view, targets, until))
    if active_denies:
        chosen_rule, free_at = active_denies[0]
        for rule_view, until in active_denies[1:]:
            if free_at is not None and (until is None or until > free_at):
                chosen_rule, free_at = rule_view, until
        return {"kind": KIND_MODEL_DENY, "rule": chosen_rule, "free_at": free_at, "allowed_profiles": []}
    if active_only:
        top_spec = max(item[0] for item in active_only)
        top_tier = [item for item in active_only if item[0] == top_spec]
        blocking = [(rule_view, targets, until) for _spec, rule_view, targets, until in top_tier
                    if not any(target_matches_profile(t, alias, default_alias, provider) for t in targets)]
        if blocking:
            chosen_rule, allowed, free_at = blocking[0]
            for rule_view, targets, until in blocking[1:]:
                if free_at is not None and (until is None or until > free_at):
                    chosen_rule, allowed, free_at = rule_view, targets, until
            return {"kind": KIND_MODEL_ONLY, "rule": chosen_rule, "free_at": free_at, "allowed_profiles": allowed}
    return None


def prefer_order(model: str | None, rules_list: list[dict], now: datetime, zone: tzinfo) -> list[str]:
    """Ordered profile targets from the highest-specificity active prefer rule for model, or []"""
    if not model or not isinstance(rules_list, list):
        return []
    best_key: tuple[tuple[int, int], int] | None = None
    best_targets: list[str] = []
    for index, raw in enumerate(rules_list):
        parsed = _valid_entry(raw)
        if not parsed:
            continue
        action, pattern, targets = parsed
        if action != "prefer" or not matches_model(pattern, model):
            continue
        try:
            is_active, _until = rules.active_until(raw, now, zone)
        except rules.RuleError:
            continue
        if not is_active:
            continue
        rank_key = (pattern_specificity(pattern, model), -index)
        if best_key is None or rank_key > best_key:
            best_key, best_targets = rank_key, targets
    return best_targets


def model_rule_text(rule: dict, strings: timefmt.Strings) -> str:
    """Localized one-line description of a model rule"""
    days = rule.get("days")
    days_text = strings.text("days.weekdays") if days == list(rules.WEEKDAYS[:5]) else (
        strings.text("days.weekend") if days == list(rules.WEEKDAYS[5:]) else (
            ",".join(strings.list("weekdays")[rules.WEEKDAYS.index(day)] for day in days) if days else strings.text("days.all")))
    span = strings.text("rule.span", **{"from": rule["from"], "to": rule["to"]}) if rule.get("from") else ""
    prefix = " ".join(part for part in (days_text if (days or span) else "", span) if part)
    targets = ", ".join(rule.get("profiles") or [])
    action = rule.get("action", "")
    body = strings.text(f"model_rule.{action}", model=rule.get("model", ""), profiles=targets)
    return " ".join(part for part in (prefix, body) if part)
