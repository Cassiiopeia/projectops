"""Human text in the user's language: local times, "resets in 1h 49m", weekly reset date and weekday
Strings live in i18n/<language>.json; code holds no user-facing sentences.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone, tzinfo
from pathlib import Path

I18N_FOLDER = Path(__file__).resolve().parent / "i18n"
SUPPORTED_LANGUAGES = ("en", "ko")
# Resets further away than this also show the date and weekday
SHOW_DATE_AFTER_HOURS = 20


class Strings:
    def __init__(self, language: str):
        self.language = language if language in SUPPORTED_LANGUAGES else "en"
        self.table = json.loads((I18N_FOLDER / f"{self.language}.json").read_text(encoding="utf-8"))
        self.fallback = self.table if self.language == "en" else json.loads(
            (I18N_FOLDER / "en.json").read_text(encoding="utf-8"))

    def text(self, path: str, **params) -> str:
        """Dotted key > formatted string; missing keys fall back to English, then to the key itself"""
        template = _lookup(self.table, path) or _lookup(self.fallback, path) or path
        try:
            return template.format(**params) if isinstance(template, str) else str(template)
        except (KeyError, IndexError, ValueError):
            return template

    def list(self, path: str) -> list:
        value = _lookup(self.table, path) or _lookup(self.fallback, path)
        return value if isinstance(value, list) else []


def _lookup(table: dict, path: str):
    node = table
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def local_text(moment: datetime | None, zone: tzinfo, strings: Strings, should_show_weekday: bool = True) -> str | None:
    """UTC moment > "2026-12-03 12:30 (Thu)" in the configured zone"""
    if moment is None:
        return None
    local = moment.astimezone(zone)
    weekday = strings.list("weekdays")[local.weekday()] if should_show_weekday and strings.list("weekdays") else ""
    return f"{local:%Y-%m-%d %H:%M}" + (f" ({weekday})" if weekday else "")


def duration_text(seconds: float, strings: Strings) -> str:
    """Seconds > "2d 3h", "1h 49m", "12m" (largest two units, minutes rounded up)"""
    minutes_total = max(0, int(-(-seconds // 60)))
    days, remainder = divmod(minutes_total, 1440)
    hours, minutes = divmod(remainder, 60)
    parts = [strings.text("duration.day", n=days) if days else None,
             strings.text("duration.hour", n=hours) if hours else None,
             strings.text("duration.minute", n=minutes) if minutes and not days else None]
    parts = [part for part in parts if part][:2]
    return strings.text("duration.join").join(parts) if parts else strings.text("duration.minute", n=0)


def reset_fields(resets_at: datetime | None, now: datetime, zone: tzinfo, strings: Strings) -> dict:
    """resets_at > resets_at_local, resets_in (text), resets_in_minutes, resets_label ("resets in 1h 49m")"""
    if resets_at is None:
        return {"resets_at_local": None, "resets_in": None, "resets_in_minutes": None, "resets_label": None}
    seconds = (resets_at - now).total_seconds()
    if seconds <= 0:
        return {"resets_at_local": local_text(resets_at, zone, strings), "resets_in": None, "resets_in_minutes": 0,
                "resets_label": strings.text("reset.passed")}
    span = duration_text(seconds, strings)
    label = strings.text("reset.in", duration=span)
    if seconds >= SHOW_DATE_AFTER_HOURS * 3600:
        label = strings.text("reset.on", when=local_text(resets_at, zone, strings), duration=span)
    return {"resets_at_local": local_text(resets_at, zone, strings), "resets_in": span,
            "resets_in_minutes": int(-(-seconds // 60)), "resets_label": label}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
