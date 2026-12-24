"""One response shape for list commands: says when the rows stop at the limit and how to get the rest."""
from __future__ import annotations

# Rows a list command returns unless --limit says otherwise (0 for all)
DEFAULT_LIST_LIMIT = 50


def limit_to_fetch(limit: int) -> int:
    """One more than asked tells whether the list was cut off"""
    return limit + 1 if limit else 0


def listing_payload(key: str, rows: list, limit: int, label: str) -> dict:
    """rows fetched with limit_to_fetch(limit) > {count, is_cut, <key>, summary, next}"""
    is_cut = bool(limit) and len(rows) > limit
    shown = rows[:limit] if is_cut else rows
    summary = f"{label}: first {len(shown)}, more exist" if is_cut else f"{label}: {len(shown)}"
    return {"count": len(shown), "is_cut": is_cut, key: shown, "summary": summary,
            "next": "the list is cut off: rerun with --limit 0 for everything" if is_cut else None}
