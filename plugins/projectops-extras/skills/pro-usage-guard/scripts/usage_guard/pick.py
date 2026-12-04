"""pick: select the best allowed profile for a model (model_rules + usage caps + prefer order + Paseo/Orca reverse map)"""
from __future__ import annotations

from datetime import datetime

from . import commands, config, model_rules, profiles, providers, timefmt


def _select_candidates(args, context: commands.Context) -> tuple[list[profiles.Profile], dict | None]:
    raw_profiles = getattr(args, "profiles", None) or []
    wanted: list[str] = []
    for item in raw_profiles:
        wanted.extend(part.strip() for part in str(item).split(",") if part.strip())
    if wanted:
        selected: list[profiles.Profile] = []
        missing: list[str] = []
        for name in wanted:
            found = profiles.find(context.profiles, name)
            if found is None:
                missing.append(name)
            elif found not in selected:
                selected.append(found)
        if missing:
            return [], commands.profile_not_found(missing, context)
        candidates = selected
    else:
        candidates = [item for item in context.profiles if providers.is_supported(item.provider)]
    provider_filter = getattr(args, "provider", None)
    if provider_filter:
        candidates = [item for item in candidates if item.provider == provider_filter]
    return candidates, None


def _prefer_rank(profile: profiles.Profile, order: list[str]) -> int:
    for idx, target in enumerate(order):
        if model_rules.target_matches_profile(target, profile.alias, profile.ref.default_alias, profile.provider):
            return idx
    return len(order)


def _earliest_free(items: list[dict]) -> tuple[str | None, str | None]:
    bounded = [(item["free_at"], item.get("free_at_local")) for item in items if item.get("free_at")]
    if not bounded:
        return None, None
    bounded.sort(key=lambda pair: pair[0])
    return bounded[0]


def cmd_pick(args) -> dict:
    context = commands.Context(args.lang)
    now = commands._check_time(getattr(args, "at", None))
    model = getattr(args, "model", None)
    strings = context.strings
    targets, error = _select_candidates(args, context)
    if error:
        return error

    m_rules = config.model_rules(context.section)
    allowed: list[profiles.Profile] = []
    rejected: list[dict] = []
    for profile in targets:
        block = model_rules.check_model_access(
            model, profile.alias, profile.ref.default_alias, profile.provider, m_rules, now, context.zone)
        if block:
            result = commands.model_block_result(profile, block, context, now, model)
            rejected.append({
                "alias": profile.alias, "provider": profile.provider, "kind": block["kind"],
                "summary": result["summary"], "free_at": result["free_at"], "free_at_local": result["free_at_local"],
            })
        else:
            allowed.append(profile)

    snapshots = commands.fetch_all(allowed, context.section) if allowed else []
    go_entries: list[tuple[profiles.Profile, dict]] = []
    for profile, snapshot in zip(allowed, snapshots):
        result = commands.check_one(profile, snapshot, context, now, model)
        if result["action"] == "go":
            go_entries.append((profile, result))
        else:
            first_block = (result.get("blocking") or [{}])[0]
            kind = first_block.get("kind") or result.get("reason") or result.get("verdict")
            rejected.append({
                "alias": profile.alias, "provider": profile.provider, "kind": kind,
                "summary": result["summary"], "free_at": result["free_at"], "free_at_local": result["free_at_local"],
            })

    order = model_rules.prefer_order(model, m_rules, now, context.zone)
    ranked_rows: list[tuple[tuple, dict]] = []
    for profile, result in go_entries:
        rank = _prefer_rank(profile, order)
        room = result.get("headroom_percent")
        sort_key = (rank, -(float(room) if room is not None else -1.0), profile.alias)
        row = {
            "alias": profile.alias, "provider": profile.provider,
            "priority_rank": rank if rank < len(order) else None,
            "headroom_percent": room,
            "agents": profiles.agents_for_profile(profile, context.section),
        }
        ranked_rows.append((sort_key, row))
    ranked_rows.sort(key=lambda pair: pair[0])
    candidates = [row for _key, row in ranked_rows]

    if candidates:
        winner = candidates[0]
        room = winner["headroom_percent"]
        summary = (strings.text("pick.go", profile=winner["alias"], room=f"{room:g}")
                   if room is not None else strings.text("pick.go_no_room", profile=winner["alias"]))
        return {
            "code": "go", "verdict": "go", "action": "go", "model": model,
            "selected": winner["alias"], "selected_agents": winner["agents"],
            "candidates": candidates, "rejected": rejected,
            "free_at": None, "free_at_local": None,
            "evaluated_at_local": timefmt.local_text(now, context.zone, strings),
            "summary": summary, "next": strings.text("pick.next_go", profile=winner["alias"]),
        }

    free_at, free_local = _earliest_free(rejected)
    summary = strings.text("pick.stop")
    if free_local:
        summary = f"{summary} {strings.text('check.free_at', when=free_local)}"
    return {
        "code": "stop", "verdict": "stop", "action": "stop", "model": model,
        "selected": None, "selected_agents": {},
        "candidates": [], "rejected": rejected,
        "free_at": free_at, "free_at_local": free_local,
        "evaluated_at_local": timefmt.local_text(now, context.zone, strings),
        "summary": summary, "next": strings.text("pick.next_stop"),
    }
