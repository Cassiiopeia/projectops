"""Whether one comment holds the proof a "Done when" line names (screenshot, gif, log, output, test, run, link, number),
or "visual" (a picture or video), the default for a line of a UI issue that names none"""
from __future__ import annotations

import re

from common.evidence import fenced_blocks, has_image, has_run_link, has_test_table, has_video

_MOTION_PATTERN = re.compile(r"https?://\S+\.(?:gif|mp4|mov|webm)\b|https://github\.com/user-attachments/assets/\S+", re.IGNORECASE)
_LINK_PATTERN = re.compile(r"https?://\S+")
_TEST_WORDS = re.compile(r"\b(?:tests?|pytest|passed|failed|assert\w*)\b|테스트|통과|실패", re.IGNORECASE)
_BEFORE_PATTERN = re.compile(r"\bbefore\b|이전|변경 전|수정 전|적용 전|전\s*[|:→>]", re.IGNORECASE)
_AFTER_PATTERN = re.compile(r"\bafter\b|이후|변경 후|수정 후|적용 후|후\s*[|:→>]", re.IGNORECASE)
_MEASURE_PATTERN = re.compile(r"\d\s*(?:ms|sec|s|min|kb|mb|gb|%|fps|tokens?|lines?|초|분|개|건|토큰|줄)(?![a-z])", re.IGNORECASE)
_DIGIT_PATTERN = re.compile(r"\d")


def has_output(body: str) -> bool:
    return any(block for _, _, block in fenced_blocks(body))


def _has_test_proof(body: str) -> bool:
    return (has_test_table(body) or has_run_link(body)
            or any(_TEST_WORDS.search(f"{context}\n{chr(10).join(block)}") for _, context, block in fenced_blocks(body)))


def number_strength(body: str) -> int:
    """0 no numbers in a table or block, 1 numbers only, 2 before and after or a named unit"""
    rows = "\n".join(line for line in body.split("\n") if line.count("|") >= 2)
    measured = rows + "\n" + "\n".join(line for _, _, block in fenced_blocks(body) for line in block)
    if not _DIGIT_PATTERN.search(measured):
        return 0
    is_compared = _BEFORE_PATTERN.search(body) and _AFTER_PATTERN.search(body)
    return 2 if is_compared or _MEASURE_PATTERN.search(measured) else 1


def has_proof(name: str, body: str) -> bool:
    """Whether one comment holds the named proof"""
    return {
        "screenshot": has_image,
        "gif": lambda text: bool(_MOTION_PATTERN.search(text)),
        "log": has_output,
        "output": has_output,
        "test": _has_test_proof,
        "run": has_run_link,
        "link": lambda text: bool(_LINK_PATTERN.search(text)),
        "number": lambda text: number_strength(text) > 0,
        "visual": lambda text: has_image(text) or has_video(text) or bool(_MOTION_PATTERN.search(text)),
    }[name](body)
