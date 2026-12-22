"""Requests file for capture: read it (Markdown or JSON), build each issue's title and body from the repo's own template.

Pure functions (no network): capture.py fetches the templates and candidates and decides new issue vs extension.
Format: skills/pro-github/references/capture-umbrella.md
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from common.done_when import SECTION_TITLES, parse_done_when
from common.gh_branch import strip_issue_decorations

# type > (title emoji, English tag, template file). The emoji is the same in every template language, so the tag
# itself is read from the template's own "copy and paste the title" comment
ISSUE_TYPES = {
    "bug": ("❗", "Bug", "bug_report"),
    "feature-request": ("🔧", "Feature Request", "feature_request"),
    "feature": ("⚙️", "Feature", "feature_request"),
    "improvement": ("🚀", "Improvement", "feature_request"),
    "design": ("🎨", "Design", "design_request"),
    "qa": ("🔍", "QA", "qa_request"),
}
DEFAULT_TYPE = "feature"

# Proof named on a "Done when" line that names none, by type (issue-driven-work.md table)
DEFAULT_PROOF = {"bug": "log", "design": "screenshot", "qa": "test"}
DEFAULT_PROOF_OTHER = "output"

# Hidden line written into a filed issue body or an extension comment, so the same request is never captured twice
CAPTURE_MARKER = "<!-- projectops:capture {key} -->"

# Owner's words kept in the background: short, the issue is not a transcript
MAX_WORDS_LENGTH = 600

_KEY_LINE = re.compile(r"^(type|category|extends|related|labels|new)\s*:\s*(.*)$", re.IGNORECASE)
_LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]?\]\s*)?(.+)$")
_HEADING_LINE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_SETEXT_RULE = re.compile(r"^\s{0,3}-{3,}\s*$")
_ATX_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")
_NUMBERS = re.compile(r"#?(\d+)")
# Dashes and the middle dot are not typed on a keyboard: issue-creation.md bans them in titles
_TITLE_PUNCTUATION = {"\u2014": ":", "\u2013": ":", "\u00b7": ","}


@dataclass
class Request:
    """One entry of the requests file"""

    index: int
    title: str
    words: str = ""
    type: str = DEFAULT_TYPE
    category: str = ""
    done_when: list[str] = field(default_factory=list)
    related: list[int] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    extends: int | None = None
    is_forced_new: bool = False

    @property
    def plain_title(self) -> str:
        """Title without emoji and [tags], used to match and to name the request"""
        return strip_issue_decorations(self.title)

    @property
    def key(self) -> str:
        """Stable id of the request: same title and words give the same key"""
        text = f"{self.plain_title.lower()}\n{' '.join(self.words.split())}"
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _numbers(value) -> list[int]:
    if isinstance(value, int):
        return [value]
    if isinstance(value, list):
        return [number for item in value for number in _numbers(item)]
    return [int(match) for match in _NUMBERS.findall(str(value or ""))]


def _words_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def _is_yes(value) -> bool:
    return value is True or str(value).strip().lower() in ("yes", "true", "1", "y")


def _request_from_dict(index: int, entry: dict, errors: list[str]) -> Request | None:
    title = str(entry.get("title") or "").strip()
    if not title:
        errors.append(f"request {index}: no title")
        return None
    kind = str(entry.get("type") or DEFAULT_TYPE).strip().lower().replace(" ", "-").replace("_", "-")
    if kind not in ISSUE_TYPES:
        errors.append(f"request {index}: unknown type {kind!r} (known: {', '.join(ISSUE_TYPES)})")
        return None
    done = entry.get("done_when") or []
    extends = _numbers(entry.get("extends"))
    return Request(
        index=index, title=title, type=kind,
        words=str(entry.get("words") or entry.get("said") or "").strip(),
        category=str(entry.get("category") or "").strip(),
        done_when=[done] if isinstance(done, str) else [str(line).strip() for line in done if str(line).strip()],
        related=_numbers(entry.get("related")), labels=_words_list(entry.get("labels")),
        extends=extends[0] if extends else None, is_forced_new=_is_yes(entry.get("new")),
    )


def _parse_json(text: str, errors: list[str]) -> list[dict]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        errors.append(f"the requests file is not valid JSON: {error}")
        return []
    entries = data.get("requests") if isinstance(data, dict) else data
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        errors.append('JSON requests file: expected a list of objects or {"requests": [...]}')
        return []
    return entries


def _parse_markdown(text: str) -> list[dict]:
    """"## title" starts a request (its "- " lines are Done when, "> " and plain lines the owner's words,
    "type:" style lines its fields); a "- " line outside any heading is a request of its own with only a title"""
    entries: list[dict] = []
    current: dict | None = None
    for raw in _HTML_COMMENT.sub("", text.replace("\r\n", "\n")).split("\n"):
        line = raw.strip()
        heading = _HEADING_LINE.match(line)
        if heading:
            current = {"title": heading.group(1), "words": [], "done_when": []}
            entries.append(current)
            continue
        if not line:
            continue
        item = _LIST_LINE.match(raw)
        if current is None:
            if item:
                entries.append({"title": item.group(1).strip()})
            continue
        key_line = _KEY_LINE.match(line)
        if key_line:
            current[key_line.group(1).lower()] = key_line.group(2).strip()
        elif item:
            current["done_when"].append(item.group(1).strip())
        else:
            current["words"].append(line.lstrip(">").strip())
    for entry in entries:
        entry["words"] = " ".join(part for part in entry.get("words", []) if part)
    return entries


def parse_requests(text: str, is_json: bool | None = None) -> tuple[list[Request], list[str]]:
    """Requests file text > (requests, errors). JSON when it starts with [ or { (or is_json), Markdown otherwise"""
    errors: list[str] = []
    stripped = text.lstrip("\ufeff").strip()
    if is_json is None:
        is_json = stripped[:1] in ("[", "{")
    entries = _parse_json(stripped, errors) if is_json else _parse_markdown(stripped)
    requests = [request for index, entry in enumerate(entries, start=1)
                if (request := _request_from_dict(index, entry, errors)) is not None]
    if not entries and not errors:
        errors.append("the requests file has no requests (Markdown: '## title' or '- title' lines; JSON: a list)")
    return requests, errors


# ── Template ──

@dataclass
class Template:
    """An issue template split into sections: [(heading, content lines)], frontmatter labels, the title-comment lines"""

    sections: list[tuple[str, list[str]]]
    labels: list[str]
    title_lines: list[str]
    source: str


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", text)).strip().lower()


def _frontmatter_labels(frontmatter: str) -> list[str]:
    match = re.search(r"^labels\s*:\s*(.+)$", frontmatter, re.MULTILINE)
    if not match:
        return []
    value = match.group(1).strip()
    if value.startswith("["):
        try:
            return [str(item) for item in json.loads(value)]
        except json.JSONDecodeError:
            value = value.strip("[]")
    return [item.strip().strip("'\"") for item in value.split(",") if item.strip().strip("'\"")]


def parse_template(text: str | None, source: str) -> Template | None:
    """Template file text > sections (setext "---" or "#" headings), labels, title comment. None when there is no text"""
    if not text:
        return None
    text = text.replace("\r\n", "\n")
    frontmatter = _FRONTMATTER.match(text)
    labels = _frontmatter_labels(frontmatter.group(1)) if frontmatter else []
    text = text[frontmatter.end():] if frontmatter else text
    title_lines = [line.strip() for comment in re.findall(r"<!--(.*?)-->", text, re.DOTALL) for line in comment.split("\n")]
    lines = _HTML_COMMENT.sub("", text).split("\n")
    sections: list[tuple[str, list[str]]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        is_setext = line.strip() and index + 1 < len(lines) and _SETEXT_RULE.match(lines[index + 1])
        atx = _ATX_HEADING.match(line)
        if is_setext or atx:
            sections.append((line.strip() if is_setext else atx.group(1).strip(), []))
            index += 2 if is_setext else 1
            continue
        if sections:
            sections[-1][1].append(line)
        index += 1
    return Template(sections=sections, labels=labels, title_lines=title_lines, source=source)


def build_title(request: Request, template: Template | None) -> str:
    """Tagged title: keeps a title that already has an emoji or [tag]; else the type's emoji and the template's own tag"""
    title = request.title
    for character, replacement in _TITLE_PUNCTUATION.items():
        title = title.replace(f" {character} ", f"{replacement} ").replace(character, replacement)
    if strip_issue_decorations(title) != title.strip():
        return title.strip()
    emoji, tag, _ = ISSUE_TYPES[request.type]
    base = emoji.replace("\ufe0f", "")
    tag_pattern = re.compile(re.escape(base) + "\ufe0f?" + r"\s*\[([^\]]+)\]")
    for line in template.title_lines if template else []:
        found = tag_pattern.match(line)
        if found:
            tag = found.group(1)
            break
    category = f"[{request.category}]" if request.category else ""
    return f"{emoji}[{tag}]{category} {title.strip()}"


def done_when_lines(request: Request) -> tuple[list[str], list[str]]:
    """The request's "Done when" lines, each naming a proof > (lines, hints). A line without proof gets the type's default"""
    proof = DEFAULT_PROOF.get(request.type, DEFAULT_PROOF_OTHER)
    hints: list[str] = []
    given = request.done_when
    if not given:
        given = [f"{request.plain_title} works as asked"]
        hints.append(f"no Done when lines were given: one default line was added (proof: {proof}); make it checkable")
    lines = []
    for number, text in enumerate(given, start=1):
        parsed = (parse_done_when(f"## Done when\n- {text}") or [None])[0]
        if parsed is not None and not parsed.proofs and not parsed.waived_reason:
            text = f"{text} (proof: {proof})"
            if request.done_when:
                hints.append(f"Done when line {number} named no proof: (proof: {proof}) was added")
        elif parsed is not None and parsed.unknown_words:
            hints.append(f"Done when line {number}: unknown proof word {', '.join(parsed.unknown_words)}")
        lines.append(text)
    if len(lines) > 5:
        hints.append(f"{len(lines)} Done when lines: 1 to 5 read best, split the request")
    return lines, hints


def _background(request: Request, related: list[str]) -> list[str]:
    words = " ".join((request.words or request.plain_title).split())
    if len(words) > MAX_WORDS_LENGTH:
        words = words[:MAX_WORDS_LENGTH].rsplit(" ", 1)[0] + " ..."
    block = [f"> {words}", ""]
    if related:
        block += [f"- Related: {', '.join(related)}", ""]
    return block


def _is_done_heading(heading: str) -> bool:
    return any(name in _plain(heading) for name in SECTION_TITLES)


def build_body(request: Request, template: Template | None, related: list[str]) -> str:
    """Body in the template's own section headings: the first section holds the owner's words (and related issues),
    the Done when section the lines. Placeholder sections are left out; a template without a Done when section gets one"""
    lines, _ = done_when_lines(request)
    done_block = [f"- [ ] {line}" for line in lines] + [""]
    sections = list(template.sections) if template and template.sections else []
    first = sections[0][0] if sections else "📝 Current problem"
    done_heading = next((heading for heading, _ in sections if _is_done_heading(heading)), "✔️ Done when")
    out = [first, "---", "", *_background(request, related), done_heading, "---", "", *done_block]
    out.append(CAPTURE_MARKER.format(key=request.key))
    return "\n".join(out).rstrip() + "\n"


def build_extension_comment(request: Request) -> str:
    """Comment added to an existing issue that already covers the request: the new ask and the lines it brings"""
    lines, _ = done_when_lines(request)
    words = " ".join((request.words or request.plain_title).split())
    return "\n".join([
        CAPTURE_MARKER.format(key=request.key),
        f"**Added ask** (captured from a list of requests): {request.plain_title}",
        "",
        f"> {words}",
        "",
        "Done when lines this ask adds (merge them into the issue's Done when section when the work starts):",
        "",
        *[f"- [ ] {line}" for line in lines],
        "",
    ])


def template_labels(template: Template | None) -> list[str]:
    return list(template.labels) if template else []
