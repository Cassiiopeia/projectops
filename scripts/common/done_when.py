""""Done when" section of an issue: parse the lines, match each named proof against the result comments

Format: a "Done when" / "완료 조건" heading (any level), list lines ending with "(proof: screenshot, log)" /
"(증거: 화면)". "(proof: none, reason)" waives one line. Rule text: skills/references/issue-driven-work.md
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from common.done_when_proofs import has_output, has_proof, number_strength
from common.evidence import has_image
from common.report_comment import REPORT_COMMENT_MARKER

SECTION_TITLES = ("done when", "완료 조건")

_HTML_COMMENT_PATTERN = re.compile(r"<!--.*?-->", re.DOTALL)
_ATX_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")
_BOLD_LINE_PATTERN = re.compile(r"^\s{0,3}(\*\*|__)(.+?)\1\s*:?\s*$")
_SETEXT_RULE_PATTERN = re.compile(r"^\s{0,3}(-{3,}|={3,})\s*$")
_LIST_ITEM_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]?\]\s*)?(.*)$")
_CHECKBOX_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[([ xX]?)\]\s*(.+)$")
_ANY_PROOF_PATTERN = re.compile(r"[(（]\s*(?:proof|증거)\s*[:：][^)）]*[)）]", re.IGNORECASE)
_PROOF_PATTERN = re.compile(r"[(（]\s*(?:proof|증거)\s*[:：]\s*([^()（）]*(?:[(（][^()（）]*[)）][^()（）]*)*)[)）]\s*\.?\s*$",
                            re.IGNORECASE)
_WAIVER_PATTERN = re.compile(r"^(?:none|없음)\b\s*(?:[,;:—–-]\s*(.*))?$", re.IGNORECASE)
_RESULT_WORDS = re.compile(r"\b(?:results?|evidence|proofs?|verification|verified)\b|결과|증거|검증", re.IGNORECASE)
# Automatic branch comment of the issue helper: its code blocks are never proof. It is recognized by a line of its own
# outside code blocks: a hidden HTML comment with its marker or signature, or the visible guide line of older versions.
# The words elsewhere in a comment do not count: a result comment may name the PROJECT-COMMON-SUH-ISSUE-HELPER workflow
_HELPER_LINE_PATTERNS = (
    re.compile(r"^<!--.*\bSUH-ISSUE-HELPER\b.*-->$"),
    re.compile(r"^<!--\s*Guide by (?:SUH-LAB|ProjectOps)\b.*-->$"),
    re.compile(r"^Guide by (?:SUH-LAB|ProjectOps)$"),
)

# Proof word > canonical name
PROOF_WORDS = {
    "screenshot": "screenshot", "화면": "screenshot", "gif": "gif", "영상": "gif", "video": "gif", "mp4": "gif", "log": "log", "로그": "log",
    "output": "output", "출력": "output", "test": "test", "테스트": "test", "run": "run", "실행": "run",
    "link": "link", "링크": "link", "number": "number", "수치": "number",
}

@dataclass
class DoneLine:
    """One "Done when" line: text, known proof words, unknown words, waiver reason"""

    text: str
    proofs: list[str] = field(default_factory=list)
    unknown_words: list[str] = field(default_factory=list)
    waived_reason: str | None = None


def _plain_title(text: str) -> str:
    """Heading text without emoji, markup and punctuation, lower case"""
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", text)).strip().lower()


def _heading_at(lines: list[str], index: int) -> str | None:
    """Title of the heading that starts at this line: ATX, bold line or setext"""
    line = lines[index]
    match = _ATX_HEADING_PATTERN.match(line)
    if match:
        return match.group(1)
    match = _BOLD_LINE_PATTERN.match(line)
    if match:
        return match.group(2)
    is_setext = (line.strip() and not _LIST_ITEM_PATTERN.match(line) and index + 1 < len(lines)
                 and _SETEXT_RULE_PATTERN.match(lines[index + 1]))
    return line if is_setext else None


def _parse_line(text: str) -> DoneLine:
    match = _PROOF_PATTERN.search(text)
    if not match:
        return DoneLine(text=text)
    line = DoneLine(text=text[:match.start()].strip())
    value = match.group(1).strip()
    waiver = _WAIVER_PATTERN.match(value)
    if waiver:
        # A waiver needs a reason, otherwise the line counts as one without proof words
        line.waived_reason = (waiver.group(1) or "").strip() or None
        return line
    for word in (item.strip().lower() for item in re.split(r"[,/+]|\band\b", value)):
        if not word:
            continue
        name = PROOF_WORDS.get(word)
        if name is None:
            line.unknown_words.append(word)
        elif name not in line.proofs:
            line.proofs.append(name)
    return line


def _visible_lines(body: str | None) -> list[str]:
    """Lines outside HTML comments and fenced blocks: a quoted example is not a statement"""
    text = _HTML_COMMENT_PATTERN.sub("", (body or "").replace("\r\n", "\n"))
    inside_fence, visible = None, []
    for line in text.split("\n"):
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if inside_fence:
            inside_fence = None if line.strip().startswith(inside_fence) else inside_fence
        elif marker:
            inside_fence = marker.group(1)[:3]
        else:
            visible.append(line)
    return visible


def parse_done_when(body: str | None) -> list[DoneLine] | None:
    """Issue body > lines of the "Done when" section. None when there is no section"""
    visible = _visible_lines(body)

    items: list[DoneLine] | None = None
    in_section = False
    for index in range(len(visible)):
        title = _heading_at(visible, index)
        if title is not None:
            in_section = any(name in _plain_title(title) for name in SECTION_TITLES)
            if in_section and items is None:
                items = []
            continue
        item = _LIST_ITEM_PATTERN.match(visible[index]) if in_section else None
        if item and item.group(1).strip():
            items.append(_parse_line(item.group(1).strip()))
    return items


def is_helper_comment(body: str) -> bool:
    """Whether a comment is the issue helper's branch comment: one of its marker lines stands alone outside code blocks"""
    inside_fence = None
    for line in (body or "").replace("\r\n", "\n").split("\n"):
        fence = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if inside_fence:
            inside_fence = None if line.strip().startswith(inside_fence) else inside_fence
        elif fence:
            inside_fence = fence.group(1)[:3]
        elif any(pattern.match(line.strip()) for pattern in _HELPER_LINE_PATTERNS):
            return True
    return False


def is_result_comment(body: str) -> bool:
    """Report marker, or a first line or heading that says result, evidence, proof or verification"""
    if is_helper_comment(body):
        return False
    if REPORT_COMMENT_MARKER in body:
        return True
    lines = [line for line in _HTML_COMMENT_PATTERN.sub("", body).split("\n") if line.strip()]
    titles = lines[:1] + [title for index in range(len(lines)) if (title := _heading_at(lines, index)) is not None]
    return any(_RESULT_WORDS.search(title) for title in titles)


def _match_key(text: str) -> str:
    """Line text for matching: proof words and markup removed, lower case, single spaces"""
    text = re.sub(r"[*_`~]", "", _ANY_PROOF_PATTERN.sub("", text))
    return re.sub(r"\s+", " ", text).strip().rstrip(".:").lower()


def _ticks_of(lines: list[DoneLine], body: str) -> dict[int, bool]:
    """Line number > ticked, for the checkbox items of one comment that repeat an issue line

    A repeated item may go on after the line text (a note about the proof)
    """
    keys = {number: _match_key(line.text) for number, line in enumerate(lines, start=1)}
    ticks: dict[int, bool] = {}
    for item in _visible_lines(body):
        match = _CHECKBOX_PATTERN.match(item)
        if not match:
            continue
        repeated = _match_key(match.group(2))
        # Longest first, so a short line never takes the item of a longer one that starts the same
        for number in sorted(keys, key=lambda number: -len(keys[number])):
            if number not in ticks and keys[number] and repeated.startswith(keys[number]):
                ticks[number] = match.group(1).lower() == "x"
                break
    return ticks


def review_done_when(lines: list[DoneLine], comments: Iterable[dict], is_strict: bool = False) -> dict:
    """Lines + comments [{url, body}], oldest first > per line links and status, missing proofs, unticked, hints

    Named proof counts in result comments only; the same proof elsewhere is reported as seen, not counted.
    A line that names no proof needs a tick. The newest result comment that repeats lines as checkboxes decides what is done: unticked is missing,
    a line it does not repeat is missing when strict and a hint otherwise
    """
    usable = [comment for comment in comments if comment.get("body") and not is_helper_comment(comment["body"])]
    results = [comment for comment in usable if is_result_comment(comment["body"])]
    deciding, ticks = None, {}
    for comment in reversed(results):
        ticks = _ticks_of(lines, comment["body"])
        if ticks:
            deciding = comment.get("url")
            break

    rows, missing, unticked, hints = [], [], [], []
    for number, line in enumerate(lines, start=1):
        row = {"line": number, "text": line.text, "proof": line.proofs, "links": [], "seen_not_counted": []}
        lacking = []
        for name in line.proofs:
            links = [comment.get("url") for comment in results if has_proof(name, comment["body"])]
            row["links"] += [link for link in links if link not in row["links"]]
            if links:
                if name == "number" and not any(number_strength(comment["body"]) == 2 for comment in results):
                    hints.append(f"line {number}: the numbers have no unit and no before/after pair")
                continue
            elsewhere = [comment.get("url") for comment in usable
                         if comment not in results and has_proof(name, comment["body"])]
            row["seen_not_counted"] += [link for link in elsewhere if link not in row["seen_not_counted"]]
            why = " (seen, not counted: that comment has no result heading)" if elsewhere else ""
            lacking.append(f"line {number}: {name}{why}")

        if ticks.get(number) is False:
            row["status"] = "missing"
            unticked.append(f"line {number}: unticked in the newest result comment")
        elif line.waived_reason:
            row["status"] = "waived"
            row["waived_reason"] = line.waived_reason
        elif deciding and number not in ticks:
            row["status"] = "missing" if is_strict else "not_matched"
            note = f"line {number}: not matched in the newest result comment"
            (unticked if is_strict else hints).append(note)
        elif lacking:
            row["status"] = "missing"
        else:
            row["status"] = "found" if line.proofs or number in ticks else "unchecked"
            # No named proof and no tick: evidence elsewhere on the issue says nothing about this line
            if row["status"] == "unchecked":
                unticked.append(f"line {number}: no proof named and not ticked in a result comment")
        missing += lacking
        if line.unknown_words:
            hints.append(f"line {number}: unknown proof word {', '.join(line.unknown_words)} "
                         f"(known: {', '.join(sorted(set(PROOF_WORDS.values())))})")
        rows.append(row)
    return {"lines": rows, "missing_proof": missing, "not_done": unticked, "decided_by": deciding, "hints": hints}


def infer_kind(title: str, labels: Iterable[str]) -> str | None:
    """bug | design from the title tag, else the type label. None when unclear"""
    tags = [tag.strip().lower() for tag in re.findall(r"\[([^\]]*)\]", title or "")]
    if any(tag in ("bug", "버그") for tag in tags):
        return "bug"
    if any(tag in ("design", "디자인") for tag in tags):
        return "design"
    return "bug" if "type: bug" in [label.lower() for label in labels] else None


def kind_hint(kind: str | None, comments: Iterable[dict]) -> str | None:
    """Hint (never a refusal) for a section whose lines name no proof"""
    bodies = [comment["body"] for comment in comments
              if comment.get("body") and not is_helper_comment(comment["body"])]
    if kind == "bug" and not any(has_output(body) or has_image(body) for body in bodies):
        return "this looks like a bug and no comment has a log or a picture of the fixed behaviour"
    if kind == "design" and not any(has_image(body) for body in bodies):
        return "this looks like a design change and no comment has a picture"
    return None


_STEPS_PATTERN = re.compile(r"reproduce|steps|재현", re.IGNORECASE)


def creation_hints(title: str, body: str, labels: Iterable[str]) -> list[str]:
    """What a new issue body lacks. Hints only: an issue is never refused for them"""
    hints = []
    lines = parse_done_when(body)
    if not lines:
        hints.append('add a "Done when" section: 1 to 5 lines, each ending with (proof: screenshot|log|test|...)')
    if infer_kind(title, labels) == "bug":
        visible = _HTML_COMMENT_PATTERN.sub("", body)
        if not (_STEPS_PATTERN.search(visible) and re.search(r"^\s*\d+[.)]\s+\S", visible, re.MULTILINE)):
            hints.append("this is a bug: add numbered steps to reproduce it")
        if not (has_image(visible) or has_output(visible)):
            hints.append("this is a bug: add a log block or a picture of the failure")
    return hints
