""""Done when" section of an issue: parse the lines, match each named proof against the result comments

Format: a "Done when" / "완료 조건" heading (any level), list lines ending with "(proof: screenshot, log)" /
"(증거: 화면)". "(proof: none, reason)" waives one line. A line may end with "— Moved to #N" (moved to a follow-up issue).
A result comment may repeat a line with "— Deferred: <reason>" or "— Moved to #N" after it.
Every line ends in one state: proven, missing, deferred or moved; a section without one readable line counts as missing.
Sub-headings of a lower level belong to the section. Rule text: skills/references/issue-driven-work.md
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from common.done_when_proofs import has_output, has_proof, number_strength
from common.evidence import has_image
from common.report_comment import REPORT_COMMENT_MARKER

SECTION_TITLES = ("done when", "완료 조건")

_COMMENT_OR_BACKTICKS_PATTERN = re.compile(r"<!--|`+")
_FENCE_PATTERN = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_ATX_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")
_BOLD_LINE_PATTERN = re.compile(r"^\s{0,3}(\*\*|__)(.+?)\1\s*:?\s*$")
_SETEXT_RULE_PATTERN = re.compile(r"^\s{0,3}(-{3,}|={3,})\s*$")
_LIST_ITEM_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]?\]\s*)?(.*)$")
_CHECKBOX_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[([ xX]?)\]\s*(.+)$")
_ANY_PROOF_PATTERN = re.compile(r"[(（]\s*(?:proof|증거)\s*[:：][^)）]*[)）]", re.IGNORECASE)
_PROOF_PATTERN = re.compile(r"[(（]\s*(?:proof|증거)\s*[:：]\s*([^()（）]*(?:[(（][^()（）]*[)）][^()（）]*)*)[)）]\s*\.?\s*$",
                            re.IGNORECASE)
_WAIVER_PATTERN = re.compile(r"^(?:none|없음)\b\s*(?:[,;:—–-]\s*(.*))?$", re.IGNORECASE)
# Line markers: "Moved to #N" ends a body line or sits in a result comment item, "Deferred: <reason>" only in a result comment
_MOVED_END_PATTERN = re.compile(r"\s*(?:[—–-]+\s*)?\bmoved to\s+#(\d+)\b\s*\.?\s*$", re.IGNORECASE)
_MOVED_PATTERN = re.compile(r"\bmoved to\s+#(\d+)\b", re.IGNORECASE)
_DEFERRED_PATTERN = re.compile(r"\bdeferred\s*[:：]\s*(\S.*?)\s*$", re.IGNORECASE)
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

# Per-line states; proven and moved let an issue close, deferred keeps it open, missing refuses
STATES = ("proven", "missing", "deferred", "moved")

# Stands in for the missing lines of a "Done when" section that has no list line
EMPTY_SECTION_ENTRY = "\"Done when\" section: no readable line (add \"- \" list lines under the heading)"

@dataclass
class DoneLine:
    """One "Done when" line: text, known proof words, unknown words, waiver reason"""

    text: str
    proofs: list[str] = field(default_factory=list)
    unknown_words: list[str] = field(default_factory=list)
    waived_reason: str | None = None
    moved_to: int | None = None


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
    moved = _MOVED_END_PATTERN.search(text)
    moved_to = int(moved.group(1)) if moved else None
    text = text[:moved.start()].rstrip() if moved else text
    match = _PROOF_PATTERN.search(text)
    if not match:
        return DoneLine(text=text, moved_to=moved_to)
    line = DoneLine(text=text[:match.start()].strip(), moved_to=moved_to)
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


def _heading_level(lines: list[str], index: int) -> int:
    """Level of the heading at this line: ATX 1-6, setext 1-2, a bold line below them all"""
    line = lines[index].lstrip()
    if _ATX_HEADING_PATTERN.match(lines[index]):
        return len(line) - len(line.lstrip("#"))
    if _BOLD_LINE_PATTERN.match(lines[index]):
        return 7
    return 1 if lines[index + 1].strip().startswith("=") else 2


def _strip_comments(line: str, has_later_close: bool) -> tuple[str, bool]:
    """Line > (text without HTML comments, whether one stays open). An opener in inline code, or never closed, is text"""
    kept, position = "", 0
    while match := _COMMENT_OR_BACKTICKS_PATTERN.search(line, position):
        if match.group().startswith("`"):
            closing = re.compile(rf"(?<!`){match.group()}(?!`)").search(line, match.end())
            end = closing.end() if closing else match.end()
            kept, position = kept + line[position:end], end
            continue
        close = line.find("-->", match.end())
        if close < 0:
            if has_later_close:
                return kept + line[position:match.start()], True
            break
        kept, position = kept + line[position:match.start()], close + 3
    return kept + line[position:], False


def _scan_lines(lines: list[str]):
    """Raw lines > (index, text without HTML comments, is code). Lines wholly inside a comment are left out;
    fenced lines are code and keep their text as is
    """
    fence, is_in_comment = None, False
    last_close = max((index for index, line in enumerate(lines) if "-->" in line), default=-1)
    for index, line in enumerate(lines):
        if fence:
            fence = None if line.strip().startswith(fence) else fence
            yield index, line, True
            continue
        if is_in_comment:
            close = line.find("-->")
            if close < 0:
                continue
            line, is_in_comment = line[close + 3:], False
        if marker := _FENCE_PATTERN.match(line):
            fence = marker.group(1)[:3]
            yield index, line, True
            continue
        text, is_in_comment = _strip_comments(line, index < last_close)
        yield index, text, False


def _split_body(body: str | None) -> list[str]:
    return (body or "").replace("\r\n", "\n").split("\n")


def _without_comments(body: str | None) -> str:
    """Body without HTML comments; code blocks stay"""
    return "\n".join(text for _, text, _ in _scan_lines(_split_body(body)))


def _visible_lines(body: str | None) -> list[str]:
    """Lines outside HTML comments and fenced blocks: a quoted example is not a statement"""
    return [text for _, text, is_code in _scan_lines(_split_body(body)) if not is_code]


def _visible_indices(lines: list[str]) -> list[int]:
    """Indices of the raw lines outside fenced blocks and multi-line comments (so an edit can find the line it read)"""
    return [index for index, _, is_code in _scan_lines(lines) if not is_code]


def section_span(lines: list[str], is_title) -> tuple[int, int, int] | None:
    """Raw lines > (heading index, first content index, end index) of the first section whose plain heading title
    passes is_title. Lines inside fenced blocks or HTML comments are never headings; end is the next heading or the end
    """
    found = None
    for index in _visible_indices(lines):
        title = _heading_at(lines, index)
        if title is None or (found and index < found[1]):
            continue
        if found:
            return found[0], found[1], index
        if is_title(_plain_title(title)):
            is_setext = not _ATX_HEADING_PATTERN.match(lines[index]) and not _BOLD_LINE_PATTERN.match(lines[index])
            found = (index, index + (2 if is_setext else 1))
    return (found[0], found[1], len(lines)) if found else None


def is_done_when_title(title: str) -> bool:
    return any(name in title for name in SECTION_TITLES)


def done_when_items(body_lines: list[str]) -> list[tuple[int, DoneLine]] | None:
    """Raw body lines > (line index, parsed line) of the "Done when" section. None when there is no section

    A section without a list line reads each paragraph as one line (index of its last raw line)
    """
    scanned = [(index, text) for index, text, is_code in _scan_lines(body_lines) if not is_code]
    visible = [text for _, text in scanned]

    items: list[tuple[int, DoneLine]] | None = None
    paragraphs: list[list[tuple[int, str]]] = [[]]
    section_level = None
    for position, (index, text) in enumerate(scanned):
        title = _heading_at(visible, position)
        if title is not None:
            level = _heading_level(visible, position)
            # A lower-level heading stays inside the section; the same or a higher level ends it
            if section_level is None or level <= section_level:
                section_level = level if is_done_when_title(_plain_title(title)) else None
                if section_level is not None and items is None:
                    items = []
            paragraphs.append([])
            continue
        if section_level is None:
            continue
        item = _LIST_ITEM_PATTERN.match(text)
        if item and item.group(1).strip():
            items.append((index, _parse_line(item.group(1).strip())))
        # A table row or a list marker is not prose; a blank line ends the paragraph
        if item or not text.strip() or text.lstrip().startswith("|"):
            paragraphs.append([])
        else:
            paragraphs[-1].append((index, text.strip()))
    if items == []:
        return [(rows[-1][0], _parse_line(" ".join(row for _, row in rows))) for rows in paragraphs if rows]
    return items


def parse_done_when(body: str | None) -> list[DoneLine] | None:
    """Issue body > lines of the "Done when" section. None when there is no section"""
    items = done_when_items(_split_body(body))
    return None if items is None else [line for _, line in items]


def unchecked_task_items(body: str | None) -> list[str]:
    """Texts of the "- [ ]" items anywhere in a body, outside code blocks and comments"""
    matches = (_CHECKBOX_PATTERN.match(line) for line in _visible_lines(body))
    return [match.group(2).strip() for match in matches if match and match.group(1) in ("", " ")]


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
    """Report marker, a first line or heading that says result, evidence, proof or verification,
    or a "Done when" heading over at least one ticked line (an unticked copy is a plan)"""
    if is_helper_comment(body):
        return False
    if REPORT_COMMENT_MARKER in body:
        return True
    lines = [line for line in _without_comments(body).split("\n") if line.strip()]
    titles = lines[:1] + [title for index in range(len(lines)) if (title := _heading_at(lines, index)) is not None]
    if any(_RESULT_WORDS.search(title) for title in titles):
        return True
    is_ticked = any(match and match.group(1) in ("x", "X") for match in map(_CHECKBOX_PATTERN.match, lines))
    return is_ticked and any(is_done_when_title(_plain_title(title)) for title in titles)


def _match_key(text: str) -> str:
    """Line text for matching: proof words and markup removed, lower case, single spaces"""
    text = re.sub(r"[*_`~]", "", _ANY_PROOF_PATTERN.sub("", text))
    return re.sub(r"\s+", " ", text).strip().rstrip(".:").lower()


def _ticks_of(lines: list[DoneLine], body: str) -> tuple[dict[int, bool], dict[int, tuple]]:
    """Line number > ticked, and line number > ("moved", N) | ("deferred", reason), for the checkbox items of one comment
    that repeat an issue line

    A repeated item may go on after the line text (a note about the proof, or a marker)
    """
    keys = {number: _match_key(line.text) for number, line in enumerate(lines, start=1)}
    ticks: dict[int, bool] = {}
    marks: dict[int, tuple] = {}
    for item in _visible_lines(body):
        match = _CHECKBOX_PATTERN.match(item)
        if not match:
            continue
        repeated = _match_key(match.group(2))
        # Longest first, so a short line never takes the item of a longer one that starts the same
        for number in sorted(keys, key=lambda number: -len(keys[number])):
            if number not in ticks and keys[number] and repeated.startswith(keys[number]):
                ticks[number] = match.group(1).lower() == "x"
                moved, deferred = _MOVED_PATTERN.search(match.group(2)), _DEFERRED_PATTERN.search(match.group(2))
                if moved:
                    marks[number] = ("moved", int(moved.group(1)))
                elif deferred:
                    marks[number] = ("deferred", deferred.group(1))
                break
    return ticks, marks


def review_done_when(lines: list[DoneLine], comments: Iterable[dict], is_strict: bool = False,
                     default_proofs: tuple = (), is_proof_waived: bool = False) -> dict:
    """Lines + comments [{url, body}], oldest first > per line links, status and state, missing proofs, unticked, hints

    Named proof counts in result comments only; the same proof elsewhere is reported as seen, not counted.
    A line that names no proof needs a tick, and also default_proofs when given (a UI issue wants a picture or video).
    Result comments repeat lines as checkboxes, and for each line the newest one that repeats it decides: unticked is
    missing; a line none repeats is missing when strict and a hint otherwise. A "Moved to #N" marker (body or that item)
    makes a line moved, a "Deferred: <reason>" marker in that item makes it deferred; neither is counted as missing.
    is_proof_waived ("Evidence: none — reason" on the issue) waives named proofs, never an unticked line
    """
    usable = [comment for comment in comments if comment.get("body") and not is_helper_comment(comment["body"])]
    results = [comment for comment in usable if is_result_comment(comment["body"])]
    deciding, ticks, marks = None, {}, {}
    for comment in results:
        repeated, repeated_marks = _ticks_of(lines, comment["body"])
        for number, is_ticked in repeated.items():
            ticks[number] = is_ticked
            marks.pop(number, None)
        marks.update(repeated_marks)
        if repeated:
            deciding = comment.get("url")

    rows, missing, unticked, hints = [], [], [], []
    for number, line in enumerate(lines, start=1):
        proofs = line.proofs or ([] if line.waived_reason else list(default_proofs))
        row = {"line": number, "text": line.text, "proof": proofs, "links": [], "seen_not_counted": []}
        if proofs and not line.proofs:
            row["proof_default"] = True
        if line.unknown_words:
            hints.append(f"line {number}: unknown proof word {', '.join(line.unknown_words)} "
                         f"(known: {', '.join(sorted(set(PROOF_WORDS.values())))})")
        mark = ("moved", line.moved_to) if line.moved_to else marks.get(number)
        if mark:
            row["status"] = row["state"] = mark[0]
            row["moved_to" if mark[0] == "moved" else "deferred_reason"] = mark[1]
            rows.append(row)
            continue
        lacking = []
        for name in proofs:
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
            lacking.append(f"line {number}: {_proof_label(name)}{why}")
        if is_proof_waived:
            lacking = []

        if ticks.get(number) is False:
            row["status"] = "missing"
            unticked.append(f"line {number}: unticked in the newest result comment that repeats it")
        elif line.waived_reason:
            row["status"] = "waived"
            row["waived_reason"] = line.waived_reason
        elif deciding and number not in ticks:
            row["status"] = "missing" if is_strict else "not_matched"
            note = f"line {number}: not matched in any result comment"
            (unticked if is_strict else hints).append(note)
        elif lacking:
            row["status"] = "missing"
        else:
            row["status"] = "found" if line.proofs or number in ticks else "unchecked"
            # No named proof and no tick: evidence elsewhere on the issue says nothing about this line
            if row["status"] == "unchecked":
                unticked.append(f"line {number}: no proof named and not ticked in a result comment")
        # Not matched in any result comment still counts as proven when it names proofs and all are found
        is_proven = row["status"] in ("found", "waived") or (row["status"] == "not_matched" and proofs and not lacking)
        row["state"] = "proven" if is_proven else "missing"
        missing += lacking
        rows.append(row)
    states = summarize_states(rows)
    if not lines:
        # A section nobody can read must not pass as "everything proven"
        unticked.append(EMPTY_SECTION_ENTRY)
        states["missing"].append(EMPTY_SECTION_ENTRY)
    return {"lines": rows, "missing_proof": missing, "not_done": unticked, "decided_by": deciding, "hints": hints,
            "states": states}


def _proof_label(name: str) -> str:
    return "picture or video (UI line default)" if name == "visual" else name


def summarize_states(rows: list[dict]) -> dict:
    """Review rows > {proven, missing, deferred, moved}: "line N: text" entries, with the reason or follow-up issue"""
    states: dict = {state: [] for state in STATES}
    for row in rows:
        entry = f"line {row['line']}: {row['text']}"
        if row["state"] == "deferred":
            entry += f" (deferred: {row['deferred_reason']})"
        elif row["state"] == "moved":
            entry += f" (moved to #{row['moved_to']})"
        states[row["state"]].append(entry)
    return states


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
        visible = _without_comments(body)
        if not (_STEPS_PATTERN.search(visible) and re.search(r"^\s*\d+[.)]\s+\S", visible, re.MULTILINE)):
            hints.append("this is a bug: add numbered steps to reproduce it")
        if not (has_image(visible) or has_output(visible)):
            hints.append("this is a bug: add a log block or a picture of the failure")
    return hints
