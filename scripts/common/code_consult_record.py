"""Does a pull request record its code-consult check: the one definition merge-pr and review-diff share

A record is a line that names code-consult and states an outcome, in English or Korean;
a "## code-consult" heading with text under it counts too. A comment counts like the text of the pull request,
because a check run after it was opened is usually reported there
"""
from __future__ import annotations

import re

# What the refusal of the merge gate shows
EXAMPLE_LINE = "code-consult: found 2, fixed 2, left 0"

# Records are written in many shapes, so a line needs only the name and a word about the outcome: a count,
# nothing found, nothing to check. A false refusal blocks work, so the rule leans towards accepting
_NAME = re.compile(r"code-consult", re.IGNORECASE)
_OUTCOME = re.compile(r"\d|\bno\b|\bnone\b|\bnothing\b|\bnot needed\b|\bclean|\bpass|\bfixed\b|docs only|documents only|"
                      r"위반|지적|문제|없[음다습어]|통과|반영|점검|문서만", re.IGNORECASE)
# Words that speak about the record or say the check did not happen; they count only in the sentence of the name,
# because the rest of a line often tells what else was not checked
_NOT_A_RECORD = re.compile(r"code-consult[`*]*\s*(?:record|line|기록|줄\s*(?:이|은|을)?\s*없)|\bnot (?:run|done)\b|\bskipped\s*$|"
                           r"found N\b|미실행|예정|안 ?(?:돌|했|함)", re.IGNORECASE)
# A to-do is not a record: an unticked box or a TODO
_TO_DO = re.compile(r"^(?:[-*]\s*\[\s\]|(?:[-*]\s*)?TODO\b)", re.IGNORECASE)
_SENTENCE_END = re.compile(r"\.\s|\s·\s|\s\|\s")
_HEADING = re.compile(r"^#+\s.*code-consult", re.IGNORECASE)


def has_record(text: str) -> bool:
    """True when one line of the text is a record; quoted lines ("> ...") are somebody else's words"""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip() and not line.lstrip().startswith(">")]
    for position, line in enumerate(lines):
        name = _NAME.search(line)
        if not name or _TO_DO.match(line) or _is_denied(line[name.start():]):
            continue
        # The name itself holds no outcome word, so it is cut out before looking for one
        if _OUTCOME.search(_NAME.sub(" ", line)):
            return True
        following = lines[position + 1] if position + 1 < len(lines) else ""
        if _HEADING.match(line) and following and not following.startswith("#") and not _is_denied(following):
            return True
    return False


def is_recorded(body: str, comments: list) -> bool:
    """The record in the pull request text or in a comment of a person or agent ([{author, body}])
    Bots are left out: a change summary may name the check without anybody having run it
    """
    return has_record(body) or any(
        has_record(comment.get("body")) for comment in comments
        if not str(comment.get("author") or "").endswith("[bot]"))


def _is_denied(from_name: str) -> bool:
    return bool(_NOT_A_RECORD.search(_SENTENCE_END.split(from_name, maxsplit=1)[0]))
