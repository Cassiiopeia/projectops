"""Refusal of secrets and contact data in style texts: they are copied into every worker brief and may be shared in git"""
from __future__ import annotations

import re
from typing import Iterator, Optional

# Kind > pattern. Commit ids (plain hex) and dates stay allowed
SENSITIVE_PATTERNS = (
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token", re.compile(r"\b(?:gh[pousr]_|github_pat_|sk-|xox[abprs]-|AKIA|AIza|npm_|glpat-)[A-Za-z0-9_\-]{12,}")),
    ("token", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.")),
    ("token", re.compile(r"(?i)\b(?:bearer|password|passwd|secret|token|api[_-]?key)\s*[:=]\s*[\"']?[^\s\"'{}<>]{8,}")),
    ("token", re.compile(r"\b(?=[A-Za-z0-9_\-]*[a-z])(?=[A-Za-z0-9_\-]*[A-Z])(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{32,}\b")),
    ("e-mail address", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+\.[A-Za-z0-9.\-]*[A-Za-z]{2,}")),
    # A four-digit first group must start with 0: a list of issue numbers (1751 1753 1745) is no phone number
    ("phone number", re.compile(r"(?<![\w.\-])(?:\+\d{1,3}[ \-]?)?\(?(?:0\d{1,3}|[1-9]\d{1,2})\)?[ \-]\d{3,4}[ \-]\d{4}(?![\w.\-])")),
    ("phone number", re.compile(r"(?<![\w.\-])(?:01[016789]\d{7,8}|\+\d{9,15})(?![\w.\-])")),
)


def sensitive_kind(value) -> Optional[str]:
    """What kind of sensitive text any string or key of value holds; None when clean. The text itself is never returned"""
    for text in _texts(value):
        for kind, pattern in SENSITIVE_PATTERNS:
            if pattern.search(text):
                return kind
    return None


def masked_match(value) -> Optional[str]:
    """The fragment that sensitive_kind matched, its letters and digits hidden but the last two: which part to rewrite"""
    for text in _texts(value):
        for _kind, pattern in SENSITIVE_PATTERNS:
            found = pattern.search(text)
            if found:
                fragment = found.group(0)
                return re.sub(r"[^\W_]", "*", fragment[:-2]) + fragment[-2:]
    return None


def _texts(value) -> Iterator[str]:
    if isinstance(value, dict):
        for name, inner in value.items():
            yield str(name)
            yield from _texts(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _texts(inner)
    elif isinstance(value, str):
        yield value
