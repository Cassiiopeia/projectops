"""What the user's network writes and reacts to: aggregate features kept on this computer, opt-in"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from linkedin_ops import browser, store

PLAYBOOK_PATH = Path(__file__).with_name("playbook.json")
MAX_ITEMS = 300
SCRIPT_SECONDS = 270


def playbook() -> dict:
    return json.loads(PLAYBOOK_PATH.read_text(encoding="utf-8"))


def _cache() -> Path:
    return store.work_folder() / "audience" / "items.json"


def saved_items() -> list[dict]:
    try:
        return json.loads(_cache().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def collect(limit: int, url: str = "/feed/") -> list[dict]:
    plan = {"mode": "collect", "url": url, "limit": max(1, min(limit, MAX_ITEMS)), "seconds": SCRIPT_SECONDS,
            "categories": {name: data["keywords"] for name, data in playbook()["categories"].items()}}
    result = browser.run_engine(plan, timeout=SCRIPT_SECONDS + 25)
    if not result.get("ok"):
        raise browser.BrowserError(result.get("code", "collect_failed"), str(result.get("error")), "doctor")
    return result["items"]


def refresh(limit: int) -> dict:
    fresh = {item["key"]: item for item in collect(limit)}
    merged = {**{item["key"]: item for item in saved_items()}, **fresh}
    _cache().parent.mkdir(parents=True, exist_ok=True)
    store.write_json(_cache(), list(merged.values())[-2000:])
    return {"read": len(fresh), "kept": len(merged)}


def _table(items: list[dict], field: str) -> list[dict]:
    """Share and median engagement per value; comments count double, and tiny groups are flagged"""
    groups: dict = {}
    for item in items:
        groups.setdefault(field_value(item, field), []).append(item["reactions"] + 2 * item["comments"])
    rows = [{"value": value, "share": round(len(scores) / len(items), 2), "count": len(scores),
             "median_engagement": statistics.median(scores), "is_small_sample": len(scores) < 5}
            for value, scores in groups.items()]
    return sorted(rows, key=lambda row: -row["count"])


def field_value(item: dict, field: str):
    if field == "length":
        return "short(<300)" if item["length"] < 300 else "medium(300-900)" if item["length"] < 900 else "long(900+)"
    if field == "hashtags":
        return "0" if not item["hashtags"] else "1-4" if item["hashtags"] <= 4 else "5+"
    return item[field]


def report(items: list[dict] | None = None) -> dict:
    items = saved_items() if items is None else items
    if not items:
        return {"count": 0}
    fields = ("category", "language", "format", "length", "hashtags", "has_bullets", "has_question", "has_link")
    return {"count": len(items), "engagement": "median of reactions + 2 x comments",
            **{field: _table(items, field) for field in fields}}


def command(args) -> dict:
    if args.action == "report":
        return {**report(), "next": "audience run" if not saved_items() else None}
    if not store.settings()["audience"]:
        return {"ok": False, "code": "audience_off",
                "error": "reading the feed is off; it keeps counts and features only, never text or names",
                "next": "ask the user, then config set --key audience --value on"}
    counts = refresh(args.limit)
    return {**counts, **report(), "summary": f"read {counts['read']} posts; {counts['kept']} kept"}
