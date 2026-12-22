"""Result evidence on an issue: kind registry, detection in issue comment bodies, per-repo level from version.yml

A new kind is one EvidenceKind entry in EVIDENCE_KINDS; finish-issue, evidence-gaps and pro-report read the registry.
Setting: version.yml metadata.template.options.evidence { level: warn | block | off, kinds: [...] } (missing = warn, every kind)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable

from common.version_options import read_template_option

# Levels: warn adds a warning and still closes, block refuses to close, off skips the check
LEVEL_WARN, LEVEL_BLOCK, LEVEL_OFF = "warn", "block", "off"
EVIDENCE_LEVELS = (LEVEL_WARN, LEVEL_BLOCK, LEVEL_OFF)
DEFAULT_LEVEL = LEVEL_WARN

# version.yml metadata.template.options key
EVIDENCE_OPTION_NAME = "evidence"

# Line shown to agents that have nothing to attach (pro-report writes it under ## Evidence)
NO_EVIDENCE_LINE_EXAMPLE = "Evidence: none — <one-line reason>"


@dataclass(frozen=True)
class EvidenceKind:
    """One kind of result evidence: name used in version.yml kinds, one-line description, detector over one body"""

    name: str
    description: str
    detect: Callable[[str], bool]


# ── Detectors ─────────────────────────────────────────────────────────────

# Markdown image, HTML <img>, or an uploaded asset URL (issue attachments, evidence release assets, image file links)
_IMAGE_PATTERNS = (
    re.compile(r"!\[[^\]]*\]\([^)\s]+[^)]*\)"),
    re.compile(r"<img\b[^>]*\bsrc\s*=", re.IGNORECASE),
    re.compile(r"https://(?:user-images\.githubusercontent\.com|private-user-images\.githubusercontent\.com"
               r"|github\.com/user-attachments/assets)/\S+", re.IGNORECASE),
    re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/releases/download/\S+\.(?:png|jpe?g|gif|webp|svg)\b", re.IGNORECASE),
    re.compile(r"https?://\S+\.(?:png|jpe?g|gif|webp)(?:\?\S*)?(?=[\s)>\]]|$)", re.IGNORECASE),
)

# Link to a recording (uploaded evidence release asset, issue attachment or any .mp4 / .mov / .webm / .m4v URL)
_VIDEO_PATTERN = re.compile(r"https?://\S+\.(?:mp4|mov|webm|m4v)\b", re.IGNORECASE)

# GitHub Actions run or job URL
_RUN_LINK_PATTERN = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/actions/runs/\d+", re.IGNORECASE)

# Heading that marks an evidence section; context words that mark a log just above a code block
_EVIDENCE_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s.*\b(evidence|verification|verified|test(?:s|ing)?|results?|logs?|output)\b"
                                       r"|^\s{0,3}#{1,6}\s.*(증거|검증|테스트|결과|로그|출력)", re.IGNORECASE)
_LOG_CONTEXT_PATTERN = re.compile(r"\b(logs?|output|stdout|stderr|console|response)\b|로그|출력|응답", re.IGNORECASE)
_FENCE_PATTERN = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)")
# Minimum non-empty lines in a fenced block for it to count as a log excerpt
LOG_EXCERPT_MINIMUM_LINES = 3
# Lines above a fence searched for a log context word (summary lines of <details> included)
_LOG_CONTEXT_LOOKBACK_LINES = 3
# Fence languages that are never logs
_NON_LOG_FENCE_LANGUAGES = {"mermaid"}

# Result column names in a test table header (English and Korean)
_RESULT_COLUMN_PATTERN = re.compile(r"\b(result|results|status|outcome|actual|pass(?:ed)?|verdict)\b|결과|상태|실제|통과|판정",
                                    re.IGNORECASE)
_TABLE_SEPARATOR_PATTERN = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")

# "Evidence: none — reason" / "증거 없음: 이유" (bold, list and quote markers allowed; the reason is required)
_NO_EVIDENCE_PATTERNS = (
    re.compile(r"^[\s>*_-]*evidence[*_]*\s*:\s*[*_]*\s*none\b[*_]*\s*[—–:-]+\s*\S.{2,}", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^[\s>*_-]*증거\s*(?:없음|:\s*없음)[*_]*\s*[—–:-]+\s*\S.{1,}", re.MULTILINE),
)


def has_image(body: str) -> bool:
    return any(pattern.search(body) for pattern in _IMAGE_PATTERNS)


def has_video(body: str) -> bool:
    return bool(_VIDEO_PATTERN.search(body))


def has_run_link(body: str) -> bool:
    return bool(_RUN_LINK_PATTERN.search(body))


def fenced_blocks(body: str) -> list[tuple[bool, str, list[str]]]:
    """Fenced blocks > (is under an evidence heading or names a log just above, lines above, non-empty content lines)"""
    lines = body.splitlines()
    heading_is_evidence = False
    blocks, index = [], 0
    while index < len(lines):
        line = lines[index]
        if re.match(r"^\s{0,3}#{1,6}\s", line):
            heading_is_evidence = bool(_EVIDENCE_HEADING_PATTERN.match(line))
        fence = _FENCE_PATTERN.match(line)
        if not fence:
            index += 1
            continue
        marker, language = fence.group(1), fence.group(2).lower()
        closing = next((position for position in range(index + 1, len(lines))
                        if lines[position].strip().startswith(marker[0] * len(marker))), len(lines))
        content_lines = [text for text in lines[index + 1:closing] if text.strip()]
        context = " ".join(lines[max(0, index - _LOG_CONTEXT_LOOKBACK_LINES):index])
        is_log_context = heading_is_evidence or bool(_LOG_CONTEXT_PATTERN.search(context))
        if language not in _NON_LOG_FENCE_LANGUAGES:
            blocks.append((is_log_context, context, content_lines))
        index = closing + 1
    return blocks


def has_log_excerpt(body: str) -> bool:
    """Fenced block of 3+ non-empty lines under an evidence heading or right after a line that mentions a log or output"""
    return any(is_log_context and len(content_lines) >= LOG_EXCERPT_MINIMUM_LINES
               for is_log_context, _, content_lines in fenced_blocks(body))


def has_test_table(body: str) -> bool:
    """Markdown table whose header has a result column and at least one data row"""
    lines = body.splitlines()
    for index in range(len(lines) - 2):
        header, separator, first_row = lines[index], lines[index + 1], lines[index + 2]
        if ("|" in header and _TABLE_SEPARATOR_PATTERN.match(separator) and "|" in first_row
                and _RESULT_COLUMN_PATTERN.search(header)):
            return True
    return False


def has_no_evidence_reason(body: str) -> bool:
    return any(pattern.search(body) for pattern in _NO_EVIDENCE_PATTERNS)


# ── Registry (order = report order) ────────────────────────────────────────
EVIDENCE_KINDS: dict[str, EvidenceKind] = {kind.name: kind for kind in (
    EvidenceKind("image", "screenshot, recording or other image (markdown, <img>, uploaded asset URL)", has_image),
    EvidenceKind("video", "link to a recording (.mp4, .mov, .webm), usually next to its GIF preview", has_video),
    EvidenceKind("run_link", "GitHub Actions run or job link", has_run_link),
    EvidenceKind("log_excerpt", f"fenced block of {LOG_EXCERPT_MINIMUM_LINES}+ lines under an evidence heading or after a line naming a log",
                 has_log_excerpt),
    EvidenceKind("test_table", "markdown table with a result column", has_test_table),
    EvidenceKind("no_evidence_reason", f"explicit '{NO_EVIDENCE_LINE_EXAMPLE}' line (or the Korean form)", has_no_evidence_reason),
)}


def find_evidence(bodies: Iterable[str], kinds: Iterable[str] | None = None) -> list[str]:
    """Issue body + comment bodies > evidence kind names found, in registry order (kinds limits which kinds count)"""
    wanted = list(kinds) if kinds is not None else list(EVIDENCE_KINDS)
    texts = [body for body in bodies if body]
    return [name for name in EVIDENCE_KINDS if name in wanted
            and any(EVIDENCE_KINDS[name].detect(text) for text in texts)]


def read_evidence_settings(version_yml_text: str | None, level_override: str | None = None) -> dict:
    """version.yml text > {level, kinds, origin, warnings}. Missing or invalid values fall back to warn and every kind"""
    block = read_template_option(version_yml_text or "", EVIDENCE_OPTION_NAME)
    settings = {"level": DEFAULT_LEVEL, "kinds": list(EVIDENCE_KINDS),
                "origin": "default (no evidence option)" if block is None else "version.yml", "warnings": []}
    block = block or {}

    # level (override flag > version.yml > default); unquoted YAML off reads as false
    configured_level = LEVEL_OFF if block.get("level") is False else block.get("level")
    level = str(level_override or configured_level or DEFAULT_LEVEL).strip().lower()
    if level not in EVIDENCE_LEVELS:
        settings["warnings"].append(f"unknown evidence level '{level}', using {DEFAULT_LEVEL} (allowed: {', '.join(EVIDENCE_LEVELS)})")
        level = DEFAULT_LEVEL
    settings["level"] = level
    if level_override:
        settings["origin"] = "--evidence-level"

    # kinds (unknown names reported and dropped; nothing usable = every kind)
    configured = block.get("kinds")
    if configured:
        names = configured if isinstance(configured, list) else [item.strip() for item in str(configured).split(",")]
        names = [str(name).strip() for name in names if str(name).strip()]
        unknown = [name for name in names if name not in EVIDENCE_KINDS]
        if unknown:
            settings["warnings"].append(f"unknown evidence kinds ignored: {', '.join(unknown)} (known: {', '.join(EVIDENCE_KINDS)})")
        known = [name for name in names if name in EVIDENCE_KINDS]
        if known:
            settings["kinds"] = known
    return settings


def describe_kinds(kinds: Iterable[str]) -> list[dict]:
    """Kind names > [{name, description}] for responses"""
    return [{"name": name, "description": EVIDENCE_KINDS[name].description} for name in kinds if name in EVIDENCE_KINDS]
