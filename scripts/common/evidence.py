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

# Heading that marks an evidence section (its sub-headings too); context words that mark a log just above a code block
_EVIDENCE_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s.*\b(evidence|verification|verified|test(?:s|ing)?|results?|logs?|output)\b"
                                       r"|^\s{0,3}#{1,6}\s.*(증거|검증|확인|테스트|결과|로그|출력)", re.IGNORECASE)
_HEADING_PATTERN = re.compile(r"^\s{0,3}(#{1,6})\s")
_LOG_CONTEXT_PATTERN = re.compile(r"\b(logs?|output|stdout|stderr|console|response|evidence)\b|로그|출력|응답|증거", re.IGNORECASE)
_FENCE_PATTERN = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)")
# Minimum non-empty lines in a fenced block for it to count as a log excerpt
LOG_EXCERPT_MINIMUM_LINES = 3
# Lines above a fence searched for a log context word (summary lines of <details> included)
_LOG_CONTEXT_LOOKBACK_LINES = 3
# Fence languages that are never logs
_NON_LOG_FENCE_LANGUAGES = {"mermaid"}
# Fence languages that hold commands to run: under a result heading too, they need the full line count
_COMMAND_FENCE_LANGUAGES = {"bash", "sh", "shell", "zsh", "powershell", "pwsh", "cmd", "bat"}

# Headings of an issue body that hold results ("🔎 Results", "## 검증"); what was expected or happened is the problem
_BODY_RESULT_TITLE_PATTERN = re.compile(r"\b(results?|verification|verified|evidence)\b|결과|검증|증거", re.IGNORECASE)
_BODY_PROBLEM_TITLE_PATTERN = re.compile(r"\b(expected|actual|problem|reproduce)\b|기대|예상|현재|실제|문제|재현", re.IGNORECASE)
_SETEXT_UNDERLINE_PATTERN = re.compile(r"^\s{0,3}(-{3,}|={3,})\s*$")

# Result column names in a test table header (English and Korean)
_RESULT_COLUMN_PATTERN = re.compile(r"\b(result|results|status|outcome|actual|output|pass(?:ed)?|verdict)\b|결과|상태|실제|출력|통과|판정|확인",
                                    re.IGNORECASE)
# A before/after comparison (table header columns here, a whole comment for number proofs)
BEFORE_PATTERN = re.compile(r"\bbefore\b|이전|변경 전|수정 전|적용 전|전\s*[|:→>]", re.IGNORECASE)
AFTER_PATTERN = re.compile(r"\bafter\b|이후|변경 후|수정 후|적용 후|후\s*[|:→>]", re.IGNORECASE)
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
    return [block[:3] for block in _scan_fences(body)]


def _scan_fences(body: str) -> list[tuple[bool, str, list[str], bool]]:
    """fenced_blocks plus is_result_output: output under an evidence heading, where one line is already a result"""
    lines = body.splitlines()
    evidence_heading_level = 0  # level of the evidence heading the current lines are under, 0 when none
    blocks, index = [], 0
    while index < len(lines):
        line = lines[index]
        if heading := _HEADING_PATTERN.match(line):
            level = len(heading.group(1))
            if not evidence_heading_level or level <= evidence_heading_level:
                evidence_heading_level = level if _EVIDENCE_HEADING_PATTERN.match(line) else 0
        fence = _FENCE_PATTERN.match(line)
        if not fence:
            index += 1
            continue
        marker, language = fence.group(1), fence.group(2).lower()
        closing = next((position for position in range(index + 1, len(lines))
                        if lines[position].strip().startswith(marker[0] * len(marker))), len(lines))
        content_lines = [text for text in lines[index + 1:closing] if text.strip()]
        context = " ".join(lines[max(0, index - _LOG_CONTEXT_LOOKBACK_LINES):index])
        is_log_context = bool(evidence_heading_level) or bool(_LOG_CONTEXT_PATTERN.search(context))
        if language not in _NON_LOG_FENCE_LANGUAGES:
            is_command = language in _COMMAND_FENCE_LANGUAGES or all(text.lstrip().startswith("$ ") for text in content_lines)
            blocks.append((is_log_context, context, content_lines, bool(evidence_heading_level) and not is_command))
        index = closing + 1
    return blocks


def has_log_excerpt(body: str) -> bool:
    """Output block under an evidence heading (any length), or 3+ lines right after a line that mentions a log or output"""
    return any(content_lines and (is_result_output or (is_log_context and len(content_lines) >= LOG_EXCERPT_MINIMUM_LINES))
               for is_log_context, _, content_lines, is_result_output in _scan_fences(body))


def has_test_table(body: str) -> bool:
    """Markdown table whose header has a result column or compares before and after, with at least one data row"""
    lines = body.splitlines()
    for index in range(len(lines) - 2):
        header, separator, first_row = lines[index], lines[index + 1], lines[index + 2]
        if ("|" in header and _TABLE_SEPARATOR_PATTERN.match(separator) and "|" in first_row
                and (_RESULT_COLUMN_PATTERN.search(header)
                     or (BEFORE_PATTERN.search(header) and AFTER_PATTERN.search(header)))):
            return True
    return False


def has_no_evidence_reason(body: str) -> bool:
    return any(pattern.search(body) for pattern in _NO_EVIDENCE_PATTERNS)


# ── Registry (order = report order) ────────────────────────────────────────
EVIDENCE_KINDS: dict[str, EvidenceKind] = {kind.name: kind for kind in (
    EvidenceKind("image", "screenshot, recording or other image (markdown, <img>, uploaded asset URL)", has_image),
    EvidenceKind("video", "link to a recording (.mp4, .mov, .webm), usually next to its GIF preview", has_video),
    EvidenceKind("run_link", "GitHub Actions run or job link", has_run_link),
    EvidenceKind("log_excerpt", f"output block under an evidence heading, or {LOG_EXCERPT_MINIMUM_LINES}+ fenced lines after a line naming a log",
                 has_log_excerpt),
    EvidenceKind("test_table", "markdown table with a result column, or Before and After columns", has_test_table),
    EvidenceKind("no_evidence_reason", f"explicit '{NO_EVIDENCE_LINE_EXAMPLE}' line (or the Korean form)", has_no_evidence_reason),
)}


def body_result_sections(body: str) -> list[str]:
    """Issue body > its result sections (# and underlined headings), each as a text under a result heading"""
    lines = body.splitlines()
    sections: list[list[str]] = []
    section_level, is_fenced = 0, False
    for index, line in enumerate(lines):
        if _FENCE_PATTERN.match(line):
            is_fenced = not is_fenced
        level, title = 0, ""
        if not is_fenced:
            heading = _HEADING_PATTERN.match(line)
            underline = _SETEXT_UNDERLINE_PATTERN.match(lines[index + 1]) if index + 1 < len(lines) else None
            if heading:
                level, title = len(heading.group(1)), line[heading.end():]
            elif underline and line.strip():
                level, title = 1 if underline.group(1).startswith("=") else 2, line
        if level and (not section_level or level <= section_level):
            is_result = bool(_BODY_RESULT_TITLE_PATTERN.search(title)) and not _BODY_PROBLEM_TITLE_PATTERN.search(title)
            section_level = level if is_result else 0
            if is_result:
                sections.append(["## Results"])
            continue
        if section_level:
            sections[-1].append(line)
    return ["\n".join(section) for section in sections]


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
