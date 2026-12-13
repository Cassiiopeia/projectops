"""What changed in the visible text between two moments — `click` and `press` put it in their reply.

Without it the reply only said that something changed, so the next call was `web text` or `web inspect` just to see what.
Input values are not part of innerText, so typed passwords are not echoed. Top frame only; iframes are still reported by
`frame_content_changed`.
"""
from __future__ import annotations

from collections import Counter

# Small on purpose: this rides on every click
MAXIMUM_LINES = 8
MAXIMUM_LINE_CHARACTERS = 80
VISIBLE_TEXT_JS = "() => document.body ? document.body.innerText : ''"
# Put in `next` when the reply carries changes
READ_ONLY_IF_NEEDED = "screen_changes lists the text that appeared or disappeared: run web text or web inspect only if you need more"


def read_visible_text(page) -> str | None:
    """None if unreadable (e.g. mid-navigation)"""
    try:
        return page.evaluate(VISIBLE_TEXT_JS)
    except Exception:
        return None


def _lines(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _extra_lines(lines: list[str], other: list[str]) -> list[str]:
    """Lines of `lines` beyond the number of times `other` has them, in order."""
    unmatched = Counter(other)
    extra = []
    for line in lines:
        if unmatched[line]:
            unmatched[line] -= 1
        else:
            extra.append(line)
    return extra


def describe_changes(before: str | None, after: str | None) -> dict | None:
    """{appeared, disappeared, more_appeared, more_disappeared} with empty ones left out. None if nothing to say."""
    if before is None or after is None:
        return None
    before_lines, after_lines = _lines(before), _lines(after)
    changes = {}
    for name, lines in (("appeared", _extra_lines(after_lines, before_lines)),
                        ("disappeared", _extra_lines(before_lines, after_lines))):
        if not lines:
            continue
        changes[name] = [line[:MAXIMUM_LINE_CHARACTERS] for line in lines[:MAXIMUM_LINES]]
        if len(lines) > MAXIMUM_LINES:
            changes[f"more_{name}"] = len(lines) - MAXIMUM_LINES
    return changes or None
