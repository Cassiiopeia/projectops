"""First use of usage-guard: recommend one cap for the accounts found, save it after one yes
Offered with a plain `status` while the usage-guard section is empty; `setup` asks for it by name
"""
from __future__ import annotations

from pathlib import Path

from . import config, first_use, rules, timefmt
from .snapshot import STATUS_OK, WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY

SKILL_ID = "pro-usage-guard"
RECOMMENDED_CAP = rules.DEFAULT_WEEKLY_CAP
RECOMMENDED_WINDOWS = (WINDOW_FIVE_HOUR, WINDOW_SEVEN_DAY)
SCRIPT = Path(__file__).resolve().parents[1] / "usage_cli.py"


def has_own_settings(data: dict) -> bool:
    return bool(data.get(config.SECTION_KEY))


def versions(rows: list) -> dict | None:
    """{language: {card, yes, change}} for the accounts whose usage was read; None with none"""
    providers = sorted({row["provider_label"] for row in rows if row["status"] == STATUS_OK})
    count = sum(1 for row in rows if row["status"] == STATUS_OK)
    if not count:
        return None
    found = {}
    for language in first_use.CARD_LANGUAGES:
        strings = timefmt.Strings(language)
        found[language] = {
            "card": strings.text("first_use.card", count=count, providers=", ".join(providers), cap=RECOMMENDED_CAP),
            "yes": first_use.command(SCRIPT, "setup", "--yes", "--lang", language),
            "change": strings.text("first_use.change")}
    return found


def attach(payload: dict, args) -> None:
    """Add the offer to a status answer about every profile"""
    if args.profile or args.provider or not payload.get("rows"):
        return
    field = first_use.offer(config.config_path(), SKILL_ID, has_own_settings, lambda: versions(payload["rows"]),
                            first_use.command(SCRIPT, "setup", "--decline"))
    if field:
        payload["first_use"] = field
        payload["next"] = first_use.next_step(payload.get("next"))


def cmd_setup(args) -> dict:
    strings = timefmt.Strings(config.language(args.lang))
    path = config.config_path()
    if args.decline:
        if not first_use.record(path, SKILL_ID, first_use.DECLINED):
            return _unreadable()
        return {"code": "declined", "summary": strings.text("first_use.declined")}
    cap = RECOMMENDED_CAP if args.cap is None else args.cap
    try:
        recommended = [rules.normalize_rule({"target": rules.ANY_TARGET, "window": window, "cap": cap})
                       for window in RECOMMENDED_WINDOWS]
    except rules.RuleError as error:
        return {"ok": False, "code": "bad_rule", "summary": str(error)}
    if not args.yes:
        return {"code": "plan", "summary": strings.text("first_use.plan", cap=f"{cap:g}"), "rules": recommended,
                "next": first_use.command(SCRIPT, "setup", "--yes")}
    section = config.load_section()
    if config.rules(section):
        return {"code": "already_configured", "summary": strings.text("first_use.kept"), "rules": config.rules(section),
                "next": "rules list shows them; rules add or rules remove changes one"}
    try:
        config.save_section({**section, "rules": recommended})
    except OSError:
        return _unreadable()
    first_use.record(path, SKILL_ID, first_use.ACCEPTED)
    return {"code": "saved", "summary": strings.text("first_use.saved", cap=f"{cap:g}"), "rules": recommended}


def _unreadable() -> dict:
    return {"ok": False, "code": "config_unreadable", "summary": "config.json could not be read or written"}
