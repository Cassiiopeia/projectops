"""profiles, rules, agent-map: read and edit the usage-guard config section (no network, no token reads)
Every edit re-reads config.json, changes this section only and returns what changed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import config, model_rules, profiles, providers, rules
from .commands import Context, fetch_snapshot, rule_text
from .snapshot import UTC_TIMESTAMP_FORMAT


def _save(section: dict, summary: str, **data) -> dict:
    path = config.save_section(section)
    return {"code": "saved", "summary": summary, "config_path": str(path), **data}


def _alias_taken(context: Context, alias: str, except_identity: str | None = None) -> bool:
    return any(alias in (item.alias, item.ref.default_alias) and item.identity != except_identity
               for item in context.profiles)


# profiles

def cmd_profiles_list(args) -> dict:
    context = Context(args.lang)
    rows = []
    for item in context.profiles:
        provider = providers.get(item.provider)
        credential = provider.locate_credential(item.ref)
        rows.append({"alias": item.alias, "default_alias": item.ref.default_alias, "provider": item.provider,
                     "provider_label": provider.LABEL, "path": item.ref.path, "source": item.ref.source,
                     "note": item.ref.note, "is_saved": item.is_saved,
                     "is_supported": providers.is_supported(item.provider),
                     "credential": {"kind": credential.kind, "location": credential.location}})
    supported = sum(1 for row in rows if row["is_supported"])
    return {"profiles": rows, "summary": f"{len(rows)} profiles ({supported} with a usage source)",
            "next": "status for usage; profiles alias --profile <default_alias> --alias <short name> to name one"}


def cmd_profiles_current(args) -> dict:
    """The profile a session with this config folder runs on (a folder signed in to a listed account is that profile)"""
    context = Context(args.lang)
    folder = profiles.normalize_path(args.folder)
    found = (profiles.find_session_profile(context.profiles, folder) if args.provider == "claude"
             else profiles.find(context.profiles, folder))
    alias = found.alias if found and found.provider == args.provider else None
    return {"alias": alias, "summary": alias or "no listed profile", "next": None}


def cmd_profiles_add(args) -> dict:
    provider = providers.get(args.provider)
    if provider is None:
        return {"ok": False, "code": "unknown_provider", "summary": f"unknown provider {args.provider}",
                "providers": sorted(providers.REGISTRY)}
    path = profiles.normalize_path(args.path)
    if not Path(path).exists():
        return {"ok": False, "code": "path_not_found", "summary": f"{path} does not exist",
                "next": "check the folder (or credential file) path and try again"}
    context = Context(args.lang)
    section = dict(context.section)
    if not args.alias:
        extra = config.extra_paths(section)
        extra.setdefault(provider.ID, [])
        if path not in extra[provider.ID]:
            extra[provider.ID].append(path)
        section["extra_paths"] = extra
        return _save(section, f"{provider.ID} path added: {path}", provider=provider.ID, path=path)
    if _alias_taken(context, args.alias, except_identity=path):
        return {"ok": False, "code": "alias_taken", "summary": f"alias {args.alias} is already used"}
    entries = [entry for entry in config.saved_profiles(section)
               if not (entry.get("provider") == provider.ID and profiles.normalize_path(entry.get("path")) == path)]
    entries.append({"alias": args.alias, "provider": provider.ID, "path": path})
    section["profiles"] = entries
    return _save(section, f"profile {args.alias} = {provider.ID} {path}", alias=args.alias, provider=provider.ID, path=path)


def cmd_profiles_alias(args) -> dict:
    context = Context(args.lang)
    profile = profiles.find(context.profiles, args.profile)
    if profile is None:
        return {"ok": False, "code": "profile_not_found", "summary": f"no profile {args.profile}",
                "known_profiles": sorted(item.alias for item in context.profiles)}
    if _alias_taken(context, args.alias, except_identity=profile.identity):
        return {"ok": False, "code": "alias_taken", "summary": f"alias {args.alias} is already used"}
    section = dict(context.section)
    entries = [entry for entry in config.saved_profiles(section)
               if not (entry.get("provider") == profile.provider
                       and profiles.normalize_path(entry.get("path")) == profile.identity)]
    entries.append({"alias": args.alias, "provider": profile.provider, "path": profile.identity})
    section["profiles"] = entries
    # Rules and agent-map entries that named the old alias follow the profile
    renamed = 0
    for rule in config.rules(section):
        if rule.get("target") == profile.alias and profile.alias != args.alias:
            rule["target"], renamed = args.alias, renamed + 1
    m_rules = config.model_rules(section)
    m_changed = False
    for rule in m_rules:
        targets = rule.get("profiles")
        if isinstance(targets, list) and profile.alias in targets and profile.alias != args.alias:
            rule["profiles"] = [args.alias if t == profile.alias else t for t in targets]
            renamed += 1
            m_changed = True
    if m_changed:
        section["model_rules"] = m_rules
    mapping = config.agent_map(section)
    for names in mapping.values():
        for name, alias in names.items():
            if alias == profile.alias:
                names[name] = args.alias
    if mapping:
        section["agent_map"] = mapping
    return _save(section, f"{profile.alias} > {args.alias} ({renamed} rules follow)", alias=args.alias,
                 previous_alias=profile.alias, rules_renamed=renamed)


def cmd_profiles_remove(args) -> dict:
    """Forget a saved alias (the profile is still discovered under its default alias); rules naming it are reported"""
    context = Context(args.lang)
    section = dict(context.section)
    entries = config.saved_profiles(section)
    kept = [entry for entry in entries if entry.get("alias") != args.alias]
    if len(kept) == len(entries):
        return {"ok": False, "code": "alias_not_saved", "summary": f"{args.alias} is not a saved alias",
                "saved_aliases": [entry["alias"] for entry in entries]}
    section["profiles"] = kept
    orphan_rules = [index for index, rule in enumerate(config.rules(section)) if rule.get("target") == args.alias]
    orphan_model_rules = [index for index, rule in enumerate(config.model_rules(section))
                          if args.alias in (rule.get("profiles") or [])]
    has_orphans = bool(orphan_rules or orphan_model_rules)
    return _save(section, f"alias {args.alias} removed", orphan_rule_indexes=orphan_rules,
                 orphan_model_rule_indexes=orphan_model_rules,
                 next="rules/model-rules remove --index N for orphan indexes, or re-add the alias" if has_orphans else None)


# rules

def cmd_rules_list(args) -> dict:
    context = Context(args.lang)
    section = context.section
    now = datetime.now(timezone.utc)
    rows = [{"index": index, **rule, "text": rule_text(rule, context.strings, now, context.zone),
             **({"expired": True} if rules.is_expired(rule, now, context.zone) else {})}
            for index, rule in enumerate(config.rules(section))]
    return {"rules": rows, "on_unknown": config.on_unknown(section),
            "ask_on_orchestration": config.ask_on_orchestration(section),
            "enforce_hook": config.enforce_hook(section),
            "enforce_prompt_hook": config.enforce_prompt_hook(section),
            "handoff_prefix": config.handoff_prefix(section),
            "on_lookup_error": config.on_lookup_error(section),
            "check_timeout_seconds": config.check_timeout_seconds(section),
            "model_rules_count": len(config.model_rules(section)),
            "rules_text": "; ".join(f"{row['target']} {row['text']}" for row in rows) or context.strings.text("rule.none"),
            "reset_soon_minutes": config.reset_soon_minutes(section),
            "reset_soon_minutes_by_window": config.reset_soon_by_window(section), "timezone": context.zone_name,
            "summary": f"{len(rows)} rules, {len(config.model_rules(section))} model rules, "
                       f"on_unknown={config.on_unknown(section)}, "
                       f"reset_soon_minutes={config.reset_soon_minutes(section)}, timezone={context.zone_name}",
            "next": "rules add / rules remove --index N / rules options / model-rules list"}


def cmd_rules_add(args) -> dict:
    context = Context(args.lang)
    default_cap = rules.DEFAULT_WEEKLY_CAP if args.window.strip().lower() == "seven_day" else None
    raw_limit = {"pace": True, "margin": args.margin if args.margin is not None else rules.DEFAULT_PACE_MARGIN} \
        if args.pace else {"cap": args.cap if args.cap is not None else default_cap}
    try:
        rule = rules.normalize_rule({"target": args.target, "window": args.window, **raw_limit,
                                     "days": args.days, "from": getattr(args, "from_time"), "to": args.to_time,
                                     "until": args.until, "exempt_on_reset_day": args.exempt_on_reset_day,
                                     "keep_near_reset": args.keep_near_reset,
                                     "until_at": _next_reset(args, context) if args.until_reset else None})
    except rules.RuleError as error:
        return {"ok": False, "code": "bad_rule", "summary": str(error)}
    if rules.is_expired(rule, datetime.now(timezone.utc), context.zone):
        return {"ok": False, "code": "bad_rule", "summary": f"--until {rule['until']} is already past ({context.zone_name})"}
    warning = _target_warning(rule["target"], context)
    section = dict(context.section)
    section["rules"] = config.rules(section) + [rule]
    return _save(section, f"rule {len(section['rules']) - 1}: {rule['target']} {rule_text(rule, context.strings, zone=context.zone)}",
                 rule=rule, warning=warning)


def _next_reset(args, context: Context) -> str:
    """The reset time of the targeted profile's window now; --until-reset needs one profile with a live reading"""
    profile = profiles.find(context.profiles, args.target)
    if profile is None:
        raise rules.RuleError("--until-reset needs one profile as --target (a provider or * has no single reset time)")
    if args.until:
        raise rules.RuleError("use --until or --until-reset, not both")
    window = fetch_snapshot(profile, context.section).window(args.window.strip().lower())
    if window is None or window.resets_at is None:
        raise rules.RuleError(f"no reset time is known for {args.window} of {args.target} now; try again or use --until")
    return window.resets_at.strftime(UTC_TIMESTAMP_FORMAT)


def _target_warning(target: str, context: Context) -> str | None:
    if target == rules.ANY_TARGET:
        return None
    if target.startswith(rules.PROVIDER_TARGET_PREFIX):
        provider_id = target[len(rules.PROVIDER_TARGET_PREFIX):]
        return None if providers.get(provider_id) else f"unknown provider {provider_id}"
    return None if profiles.find(context.profiles, target) else f"no profile named {target} on this machine yet"


def cmd_rules_remove(args) -> dict:
    context = Context(args.lang)
    section = dict(context.section)
    current = config.rules(section)
    if not 0 <= args.index < len(current):
        return {"ok": False, "code": "bad_index", "summary": f"no rule {args.index} ({len(current)} rules)"}
    removed = current.pop(args.index)
    section["rules"] = current
    return _save(section, f"rule {args.index} removed: {removed.get('target')} {rule_text(removed, context.strings)}",
                 removed=removed)


def cmd_rules_options(args) -> dict:
    context = Context(args.lang)
    section = dict(context.section)
    changes = {}
    if args.on_unknown:
        changes["on_unknown"] = args.on_unknown
    if args.on_lookup_error:
        changes["on_lookup_error"] = args.on_lookup_error
    if args.check_timeout_seconds is not None:
        if not 1 <= args.check_timeout_seconds <= config.MAX_CHECK_TIMEOUT_SECONDS:
            return {"ok": False, "code": "bad_value",
                    "summary": f"check_timeout_seconds must be 1 to {config.MAX_CHECK_TIMEOUT_SECONDS}"}
        changes["check_timeout_seconds"] = args.check_timeout_seconds
    if args.reset_soon_minutes is not None:
        if args.reset_soon_minutes < 0:
            return {"ok": False, "code": "bad_value", "summary": "reset_soon_minutes must be 0 or more"}
        changes["reset_soon_minutes"] = args.reset_soon_minutes
    if args.reset_soon_minutes_for:
        by_window = config.reset_soon_by_window(section)
        for pair in args.reset_soon_minutes_for:
            window, _, value = pair.partition("=")
            window, value = window.strip().lower(), value.strip().lower()
            if not window or not value:
                return {"ok": False, "code": "bad_value", "summary": f"--reset-soon-minutes-for needs WINDOW=MINUTES or WINDOW=default, got {pair}"}
            if value == "default":
                by_window.pop(window, None)
                continue
            try:
                minutes = int(value)
            except ValueError:
                return {"ok": False, "code": "bad_value", "summary": f"minutes must be a whole number, got {value}"}
            if minutes < 0:
                return {"ok": False, "code": "bad_value", "summary": "minutes must be 0 or more"}
            by_window[window] = minutes
        changes["reset_soon_minutes_by_window"] = by_window
    if args.enforce_hook:
        changes["enforce_hook"] = args.enforce_hook == "on"
    if getattr(args, "enforce_prompt_hook", None):
        changes["enforce_prompt_hook"] = args.enforce_prompt_hook == "on"
    if getattr(args, "handoff_prefix", None) is not None:
        prefix = args.handoff_prefix.strip()
        if not prefix:
            return {"ok": False, "code": "bad_value", "summary": "handoff_prefix must not be empty"}
        changes["handoff_prefix"] = prefix
    if args.ask_on_orchestration:
        changes["ask_on_orchestration"] = args.ask_on_orchestration == "on"
    if args.timezone:
        _zone, name = config.timezone_of({"timezone": args.timezone})
        if name != args.timezone:
            return {"ok": False, "code": "bad_value", "summary": f"unknown time zone {args.timezone}"}
        changes["timezone"] = args.timezone
    if not changes:
        return cmd_rules_list(args)
    section.update(changes)
    return _save(section, ", ".join(f"{key}={value}" for key, value in changes.items()), changes=changes)



# model-rules

def cmd_model_rules_list(args) -> dict:
    context = Context(args.lang)
    rows = [{"index": index, **rule, "text": model_rules.model_rule_text(rule, context.strings)}
            for index, rule in enumerate(config.model_rules(context.section))]
    return {"model_rules": rows,
            "model_rules_text": "; ".join(row["text"] for row in rows) or context.strings.text("model_rule.none"),
            "summary": f"{len(rows)} model rules",
            "next": "model-rules add / model-rules remove --index N / pick --model <model>"}


def cmd_model_rules_add(args) -> dict:
    context = Context(args.lang)
    try:
        rule = model_rules.normalize_model_rule({
            "action": args.rule_action, "model": args.model, "profiles": args.profiles,
            "days": args.days, "from": getattr(args, "from_time"), "to": args.to_time,
        })
    except rules.RuleError as error:
        return {"ok": False, "code": "bad_rule", "summary": str(error)}
    warnings = [msg for target in rule["profiles"] if (msg := _target_warning(target, context))]
    section = dict(context.section)
    section["model_rules"] = config.model_rules(section) + [rule]
    text = model_rules.model_rule_text(rule, context.strings)
    return _save(section, f"model rule {len(section['model_rules']) - 1}: {text}",
                 rule=rule, text=text, warning="; ".join(warnings) if warnings else None)


def cmd_model_rules_remove(args) -> dict:
    context = Context(args.lang)
    section = dict(context.section)
    current = config.model_rules(section)
    if not 0 <= args.index < len(current):
        return {"ok": False, "code": "bad_index", "summary": f"no model rule {args.index} ({len(current)} rules)"}
    removed = current.pop(args.index)
    section["model_rules"] = current
    text = model_rules.model_rule_text(removed, context.strings)
    return _save(section, f"model rule {args.index} removed: {text}", removed=removed)

# agent-map

def cmd_agent_map_set(args) -> dict:
    context = Context(args.lang)
    if profiles.find(context.profiles, args.alias) is None:
        return {"ok": False, "code": "profile_not_found", "summary": f"no profile {args.alias}",
                "known_profiles": sorted(item.alias for item in context.profiles)}
    section = dict(context.section)
    mapping = config.agent_map(section)
    mapping.setdefault(args.tool, {})[args.name] = args.alias
    section["agent_map"] = mapping
    return _save(section, f"{args.tool}:{args.name} > {args.alias}", agent=f"{args.tool}:{args.name}", alias=args.alias)


def cmd_agent_map_list(args) -> dict:
    context = Context(args.lang)
    mapping = config.agent_map(context.section)
    return {"agent_map": mapping, "summary": f"{sum(len(names) for names in mapping.values())} names mapped",
            "next": "check --agent <tool>:<name>; Paseo names also resolve through ~/.paseo/config.json"}
