"""Umbrella status block: find, render and replace the marked table in a parent issue body. Pure functions (no network)

Only the text between the two markers is ever rewritten; the rest of the parent body stays byte for byte.
"""
from __future__ import annotations

import re
from collections import Counter

START_MARKER = "<!-- projectops:umbrella-status:start -->"
END_MARKER = "<!-- projectops:umbrella-status:end -->"
HEADING = "### Child issues"

MODE_SUB_ISSUES = "sub_issues"
MODE_TASK_LIST = "task_list"

# Statuses of an issue-proof line that count as settled for the "N of M" count
_SETTLED_LINE_STATUSES = ("found", "waived")
_MAX_TITLE_LENGTH = 80
_NONE_VALUES = {"", "none", "no", "n/a", "na", "-", "\u2014", "nothing"}

_ROW_CHILD = re.compile(r"^\|\s*#(\d+)\s*\|")
_TASK_CHILD = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+#(\d+)\b")
_OWNER_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**(?:owner|agent)\**\s*:\s*(.+?)\s*$", re.IGNORECASE)
_BLOCKER_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**(?:blockers?|blocked by)\**\s*:\s*(.+?)\s*$", re.IGNORECASE)
_DECISION_NEEDED = re.compile(r"^\s*(?:[-*]\s+)?\**decision needed\**\s*:\s*(.+?)\s*$", re.IGNORECASE)
_DECISION_MADE = re.compile(r"^\s*(?:[-*]\s+)?\**decision made\**\s*:", re.IGNORECASE)


def find_block(body: str) -> tuple[int, int] | None:
    """(start, end) offsets of the marked block, end past the end marker. None when the body has none"""
    start = (body or "").find(START_MARKER)
    if start < 0:
        return None
    end = body.find(END_MARKER, start)
    return None if end < 0 else (start, end + len(END_MARKER))


def block_children(body: str) -> list[int]:
    """Child numbers listed in the block (table rows and task list), in order, once each"""
    span = find_block(body)
    if not span:
        return []
    found: list[int] = []
    for line in body[span[0]:span[1]].split("\n"):
        match = _ROW_CHILD.match(line.strip()) or _TASK_CHILD.match(line)
        if match and int(match.group(1)) not in found:
            found.append(int(match.group(1)))
    return found


def _cell(text) -> str:
    text = " ".join(str(text or "").split()).replace("|", "\\|")
    return text if len(text) <= _MAX_TITLE_LENGTH else text[:_MAX_TITLE_LENGTH - 3].rstrip() + "..."


def render_block(rows: list[dict], mode: str) -> str:
    """Rows [{number, title, state, owner, proof, blocker}] > the whole marked block. Same rows give the same text"""
    closed = sum(1 for row in rows if row["state"].startswith("closed"))
    proven = sum(1 for row in rows if row["proof"] == "proven")
    lines = [START_MARKER, HEADING, "",
             f"{closed} of {len(rows)} closed, {proven} proven. Refreshed by `pro-github umbrella`; edits inside this block are replaced.", "",
             "| Child | Title | State | Owner | Proof | Blocker |", "|---|---|---|---|---|---|"]
    lines += [f"| #{row['number']} | {_cell(row['title'])} | {_cell(row['state'])} | {_cell(row['owner'])} | "
              f"{_cell(row['proof'])} | {_cell(row['blocker'])} |" for row in rows]
    if not rows:
        lines.append("| | no child issues yet | | | | |")
    if mode == MODE_TASK_LIST and rows:
        lines += [""] + [f"- [{'x' if row['state'].startswith('closed') else ' '}] #{row['number']}" for row in rows]
    lines.append(END_MARKER)
    return "\n".join(lines)


def replace_block(body: str, block: str) -> str:
    """Body with the block replaced in place, or appended after a blank line when there is none"""
    body = body or ""
    span = find_block(body)
    if span:
        return body[:span[0]] + block + body[span[1]:]
    if not body.strip():
        return f"{block}\n"
    separator = "\n" if body.endswith("\n") else "\n\n"
    return f"{body}{separator}{block}\n"


def state_text(state: str | None, state_reason: str | None) -> str:
    if state == "closed" and state_reason == "not_planned":
        return "closed (not planned)"
    return state or "unknown"


def summarize_proof(proof: dict) -> str:
    """issue-proof JSON > one cell. Per line statuses are counted as issue-proof names them, so new statuses show as they are"""
    if not isinstance(proof, dict) or proof.get("code") not in ("proven", "proof_missing"):
        return f"unknown ({(proof or {}).get('code', 'no answer')})"
    if proof.get("is_proven"):
        return "proven"
    lines = ((proof.get("done_when") or {}).get("lines")) or []
    if not lines:
        return "evidence found" if proof.get("evidence_found") else "no evidence yet"
    counts = Counter(str(line.get("status") or "unknown") for line in lines)
    settled = sum(counts[status] for status in _SETTLED_LINE_STATUSES)
    rest = ", ".join(f"{count} {status.replace('_', ' ')}" for status, count in sorted(counts.items())
                     if status not in _SETTLED_LINE_STATUSES)
    return f"{settled} of {len(lines)} lines proven" + (f" ({rest})" if rest else "")


def _first_value(pattern: re.Pattern, text: str) -> str | None:
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        match = pattern.match(line)
        if match and match.group(1).strip(" *_`").lower() not in _NONE_VALUES:
            return match.group(1).strip(" *_`")
    return None


def find_owner(issue: dict) -> str:
    """Assignees, else an "Owner:" or "Agent:" line in the body, else unassigned"""
    if issue.get("assignees"):
        return ", ".join(f"@{login}" for login in issue["assignees"])
    return _first_value(_OWNER_LINE, issue.get("body") or "") or "unassigned"


def find_blocker(issue: dict, comments: list[dict]) -> str:
    """Open issue: newest open "Decision needed:" or "Blocker:" line (comments newest first, then the body); closed: none"""
    if issue.get("state") == "closed":
        return "-"
    for comment in reversed(comments or []):
        body = comment.get("body") or ""
        if any(_DECISION_MADE.match(line) for line in body.split("\n")):
            break
        needed = _first_value(_DECISION_NEEDED, body)
        if needed:
            return f"Decision needed: {needed}"
        blocker = _first_value(_BLOCKER_LINE, body)
        if blocker:
            return blocker
    return _first_value(_BLOCKER_LINE, issue.get("body") or "") or "-"
