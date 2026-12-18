"""Issues that change what a person sees: how they are recognized, and whether a comment shows the result visually

A recommendation only: finish-issue and issue-proof add a visual_evidence_recommended warning, evidence-gaps lists the
issue as info, nothing is refused (the repo evidence level never changes this).
"""
from __future__ import annotations

import re
from typing import Iterable

from common.done_when import is_helper_comment, parse_done_when
from common.evidence import has_image, has_video

VISUAL_EVIDENCE_WARNING_CODE = "visual_evidence_recommended"

# Added to every warning so the agent knows what to attach
VISUAL_EVIDENCE_HINT = ("attach before/after captures, plus a GIF or mp4 when something moves or a flow changes "
                        "(pro-github upload-image takes png, jpg, gif, webp, mp4, mov and webm)")

# Words that mark a UI issue in a label ("area: ui", "type: design") or a title tag ("[UI]"), lower case
_VISUAL_WORDS = frozenset({"ui", "ux", "design", "frontend", "front-end", "디자인", "화면", "프론트엔드"})
_TITLE_TAG_PATTERN = re.compile(r"\[([^\]]+)\]")

# UI file named in the issue or a comment (a report lists the changed files): a screens/widgets/pages folder two levels
# down, or a view-layer file type. A bare word such as "components/" in prose does not match
_VISUAL_PATH_PATTERN = re.compile(
    r"(?:[\w.@-]+/)+(?:presentation|screens?|pages|widgets|views|components)/[\w.@-]+"
    r"|[\w.@-]+\.(?:tsx|jsx|vue|svelte|css|scss|storyboard|xib)\b", re.IGNORECASE)

# Proof words in a "Done when" line that ask for a picture or recording
_VISUAL_PROOF_NAMES = ("screenshot", "gif")


def has_visual(body: str) -> bool:
    """Whether one comment shows the result: an image, a GIF or a recording link"""
    return has_image(body) or has_video(body)


def _label_word(label: str) -> str:
    """'area: ui' > 'ui'"""
    return label.rsplit(":", 1)[-1].strip().lower()


def visual_reasons(issue: dict, comments: Iterable[dict]) -> list[str]:
    """Issue + comments > why it looks like a UI change (empty = not recognized). Signals, strongest first:
    a label, a title tag, a Done when line asking for a screenshot or GIF, a UI file path in the issue or a comment
    """
    reasons = []
    reasons += [f"label '{label}'" for label in issue.get("labels") or [] if _label_word(label) in _VISUAL_WORDS]
    reasons += [f"title tag [{tag}]" for tag in _TITLE_TAG_PATTERN.findall(issue.get("title") or "")
                if tag.strip().lower() in _VISUAL_WORDS]
    for line in parse_done_when(issue.get("body")) or []:
        asked = [name for name in line.proofs if name in _VISUAL_PROOF_NAMES]
        if asked and not line.waived_reason:
            reasons.append(f"a Done when line asks for a {asked[0]} proof")
            break
    texts = [issue.get("body") or ""] + [comment.get("body") or "" for comment in comments if not is_helper_comment(comment.get("body") or "")]
    path = next((match.group(0) for text in texts if (match := _VISUAL_PATH_PATTERN.search(text))), None)
    if path:
        reasons.append(f"a UI file is named ({path})")
    return reasons


def review_visual_evidence(issue: dict, comments: list[dict]) -> dict:
    """Issue + comments > {is_expected, reasons, is_missing, code, hint}. Missing = recognized as UI and no comment shows a picture,
    GIF or recording (the issue body does not count, and an 'Evidence: none' line does not either)
    """
    reasons = visual_reasons(issue, comments)
    is_missing = bool(reasons) and not any(has_visual(comment.get("body") or "") for comment in comments)
    review = {"is_expected": bool(reasons), "reasons": reasons, "is_missing": is_missing}
    if is_missing:
        review.update(code=VISUAL_EVIDENCE_WARNING_CODE, hint=VISUAL_EVIDENCE_HINT)
    return review


def visual_warning(number: int, review: dict) -> str | None:
    """One warning line for finish-issue and issue-proof; None when nothing is missing"""
    if not review["is_missing"]:
        return None
    return (f"#{number} {VISUAL_EVIDENCE_WARNING_CODE}: looks like a UI change ({'; '.join(review['reasons'])}) and no comment "
            f"shows a picture, GIF or recording of the result: {review['hint']}")
