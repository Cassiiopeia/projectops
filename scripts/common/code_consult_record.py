"""The code-consult record of a pull request (English or Korean): the one definition merge-pr and review-diff share
A line naming the check with its outcome, or its heading with text under it, in the PR text or a comment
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
                           r"found N\b|미실행|예정|안 ?(?:돌|했|함)|"
                           # Negations of the run or the check itself; "one finding not fixed" stays a record
                           r"(?:점검|검사|실행|기록)(?:은|는|을|를)? ?하지(?:는)? ?않|돌리지(?:는)? ?않|못 ?(?:돌|실행)|"
                           r"code-consult[`*]*\s*(?:은|는|을|를)?\s*(?:점검 ?)?(?:생략|하지(?:는)? ?않)|"
                           r"code-consult[`*]*\s*(?:was )?skipped\s*(?:[,.;(]|because\b)", re.IGNORECASE)
# A to-do is not a record: an unticked box or a TODO
_TO_DO = re.compile(r"^(?:[-*]\s*\[\s\]|(?:[-*]\s*)?TODO\b)", re.IGNORECASE)
_SENTENCE_END = re.compile(r"\.\s|\s·\s|\s\|\s")
_HEADING = re.compile(r"^#+\s.*code-consult", re.IGNORECASE)


def has_record(text: str) -> bool:
    """True when one line of the text is a record; quoted lines ("> ...") are somebody else's words"""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip() and not line.lstrip().startswith(">")]
    for position, line in enumerate(lines):
        name = _NAME.search(line)
        if not name or _TO_DO.match(line) or _DENIED_BEFORE_NAME.search(line) or _is_denied(line[name.start():]):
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


# A negation that comes before the name: "I did not run code-consult"
_DENIED_BEFORE_NAME = re.compile(r"(?:\bnot|n't) (?:run|do|done) [`*]*code-consult", re.IGNORECASE)


def _is_denied(from_name: str) -> bool:
    return bool(_NOT_A_RECORD.search(_SENTENCE_END.split(from_name, maxsplit=1)[0]))
