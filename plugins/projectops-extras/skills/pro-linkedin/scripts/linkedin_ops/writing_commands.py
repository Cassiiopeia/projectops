"""CLI handlers of the writing side: sources, backlog, series, calendar, voice and draft check"""
from __future__ import annotations

import sys

from linkedin_ops import audience, backlog, sources, store, writing

LIST_OPTIONS = ("sources", "note_folders", "blocked_words", "company_folders", "disclosure")


def setup(args) -> dict:
    chosen = backlog.load("writing_options", {})
    if args.action == "show":
        return {"options": backlog.options(), "available_sources": sorted(sources.SOURCES),
                "next": "writing set --key sources --value github,sessions"}
    key, value = args.key, args.value
    if key == "themes":
        name, _, words = (value or "").partition("=")
        themes = chosen.get("themes", {})
        themes.pop(name, None) if args.action == "unset" else themes.update(
            {name: [w.strip() for w in words.split(",") if w.strip()]})
        chosen["themes"] = themes
    elif key in LIST_OPTIONS:
        items = [v.strip() for v in (value or "").split("|" if key == "disclosure" else ",") if v.strip()]
        chosen[key] = [] if args.action == "unset" else items
    elif key in ("days", "per_week"):
        if args.action == "set" and not str(value).isdigit():
            raise store.SettingError(f"{key} takes a number")
        chosen.pop(key, None) if args.action == "unset" else chosen.update({key: int(value)})
    elif key in ("github_user", "include_private"):
        chosen.pop(key, None) if args.action == "unset" else chosen.update(
            {key: value == "on" if key == "include_private" else value})
    else:
        raise store.SettingError("unknown key; see writing show")
    backlog.save("writing_options", chosen)
    return {"options": backlog.options(), "summary": f"{key} saved"}


def topics(args) -> dict:
    chosen = backlog.options()
    if args.action == "refresh":
        names = args.sources.split(",") if args.sources else chosen["sources"]
        if not names:
            return {"ok": False, "code": "no_sources", "error": "no sources are chosen; all are optional and off",
                    "next": "ask the user, then writing set --key sources --value github,sessions"}
        return {**backlog.refresh(names, args.days or chosen["days"]), "next": "topics list"}
    if args.action == "add":
        if not args.title:
            raise store.SettingError("topics add needs --title (a fact the user told)")
        item = sources.topic("told", args.title, args.date or "")
        added = backlog.add([item])
        row = next(r for r in backlog.listed(limit=10_000) if r["title"] == item["title"])
        if args.category:
            row = backlog.change(row["id"], category=args.category)
        return {"added": added, "topic": row}
    if args.action == "set":
        row = backlog.change(args.id, status=args.status, category=args.category, theme=args.theme)
        return {"topic": row}
    rows = backlog.listed(args.category or "", args.theme or "", args.series or "", args.status or "", args.limit)
    return {"topics": rows, "total": len(backlog.load("backlog", {})),
            "company_check": backlog.COMPANY_CHECK if any(r["is_company"] for r in rows) else [],
            "disclosure_rules": chosen["disclosure"],
            "playbook": {name: audience.playbook()["categories"].get(name) for name in {r["category"] for r in rows[:5]}}}


def series(args) -> dict:
    if args.action == "add":
        if not args.name or not args.ids:
            raise store.SettingError("series add needs --name and --ids")
        return {"episodes": backlog.make_series(args.name, args.ids.split(","))}
    per_week = args.per_week or backlog.options()["per_week"]
    slots = backlog.calendar(args.weeks, per_week)
    due = [s for s in slots if (s["status"] != "ready")][:1]
    return {"calendar": slots, "per_week": per_week, "next_to_write": due[0] if due else None,
            "next": "write the draft, then draft check" if due else "series add"}


def voice(args) -> dict:
    if args.action == "show":
        return {"voice": writing.voice(), "playbook_common": audience.playbook()["common"]}
    return {"voice": writing.change_voice(args.key, args.value or "", args.action == "unset")}


def draft_check(args) -> dict:
    text = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    flags = writing.check(text)
    return {"flags": flags, "characters": len(text), "rules": writing.voice()["rules"],
            "summary": "no rule broken" if not flags else f"{len(flags)} point(s) to fix before showing"}
