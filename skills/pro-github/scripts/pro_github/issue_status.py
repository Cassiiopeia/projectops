"""The "Status" section of an issue: who holds the work, where, the last and next step, blockers. Read by resume, written by set-status

Format (issue body or a comment), a heading whose title starts with "Status", then one "Field: value" line per field:

    ## Status
    - Owner: worker-2 (Claude Code)
    - Branch: 20261222_#12_title (worktree ../w12)
    - Last step: per-line states in issue-proof
    - Next step: close gate in finish-issue
    - Blockers: none
    - Updated: 2026-12-22T10:00:00Z

The newest wins: a status comment wins over the body section unless the body's Updated time is later.
Rule text: skills/references/issue-driven-work.md
"""
from __future__ import annotations

import datetime
import re

from common.done_when import is_helper_comment, section_span

# Field key > label written and the words read for it (lower case)
FIELDS = {
    "owner": ("Owner", ("owner", "agent", "assignee")),
    "branch": ("Branch", ("branch", "worktree", "branch or worktree")),
    "last_step": ("Last step", ("last step", "last", "done")),
    "next_step": ("Next step", ("next step", "next")),
    "blockers": ("Blockers", ("blockers", "blocker", "blocked by")),
    "updated": ("Updated", ("updated", "updated at")),
}
_FIELD_LINE_PATTERN = re.compile(r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?([A-Za-z][A-Za-z ]*?)(?:\*\*|__)?\s*[:：]\s*(.*?)\s*$")
_WORD_TO_FIELD = {word: key for key, (_, words) in FIELDS.items() for word in words}


def is_status_title(title: str) -> bool:
    """Plain heading title > whether it opens a Status section ("status", "status (agent)", "status update")"""
    return title == "status" or title.startswith("status ")


def _span(lines: list[str]):
    return section_span(lines, is_status_title)


def parse_status(body: str | None) -> dict | None:
    """Body text > {owner, branch, last_step, next_step, blockers, updated} (missing fields None). None without a section"""
    lines = (body or "").replace("\r\n", "\n").split("\n")
    span = _span(lines)
    if span is None:
        return None
    status = dict.fromkeys(FIELDS)
    for line in lines[span[1]:span[2]]:
        match = _FIELD_LINE_PATTERN.match(line)
        key = _WORD_TO_FIELD.get(match.group(1).strip().lower()) if match else None
        if key and status[key] is None:
            status[key] = match.group(2) or None
    return status


def render_status(status: dict) -> list[str]:
    """Fields > the section lines, heading first, fields in a fixed order (empty fields left out)"""
    return ["## Status", *(f"- {label}: {status[key]}" for key, (label, _) in FIELDS.items() if status.get(key))]


def replace_status(body: str | None, status: dict) -> str:
    """Body with its Status section replaced, or the section appended at the end"""
    text = (body or "").replace("\r\n", "\n")
    lines = text.split("\n")
    span = _span(lines)
    if span is None:
        return text.rstrip("\n") + ("\n\n" if text.strip() else "") + "\n".join(render_status(status)) + "\n"
    tail = lines[span[2]:]
    return "\n".join(lines[:span[0]] + render_status(status) + ([""] + tail if tail else [""]))


def now_text() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _time_of(text: str | None) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat((text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def newest_status(issue: dict, comments: list[dict]) -> dict | None:
    """Issue + comments (oldest first) > {status, source, url, at} of the newest Status section. None when there is none

    A comment's time is when it was posted; the body section's time is its Updated field (none: older than any comment)
    """
    from_comment = None
    for comment in reversed(comments):
        body = comment.get("body") or ""
        status = None if is_helper_comment(body) else parse_status(body)
        if status:
            from_comment = {"status": status, "source": "comment", "url": comment.get("url"),
                            "at": status.get("updated") or comment.get("created_at")}
            break
    body_status = parse_status(issue.get("body"))
    from_body = body_status and {"status": body_status, "source": "body", "url": issue.get("url"), "at": body_status.get("updated")}
    if not (from_comment and from_body):
        return from_comment or from_body
    body_time, comment_time = _time_of(from_body["at"]), _time_of(from_comment["at"])
    return from_body if body_time and (not comment_time or body_time > comment_time) else from_comment
