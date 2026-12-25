"""Facts read from a unified diff and a pull request text: risk classes, tests touched, left-over lines, expected lines
Nothing here scores a change; the lead judges
"""
from __future__ import annotations

import re
from collections import Counter

from .data_review import DATA_CHANGE_LINES, DATA_CHANGE_PATHS

# First match wins, so a test of a login is a test and a migration under config is data
CLASS_PATTERNS = (
    ("docs", re.compile(r"\.(md|mdx|rst|txt)$|(^|/)docs?/", re.IGNORECASE)),
    ("test", re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|(_test|\.test|\.spec|Test|Tests)\.\w+$")),
    ("ci", re.compile(r"(^|/)\.github/|(^|/)(Dockerfile|Jenkinsfile|Fastfile)$|(^|/)fastlane/", re.IGNORECASE)),
    ("data", re.compile(DATA_CHANGE_PATHS.pattern + r"|\.sql$", re.IGNORECASE)),
    ("account_money", re.compile(r"auth|login|token|secret|password|credential|permission|payment|billing|purchase", re.IGNORECASE)),
    ("config", re.compile(r"\.(ya?ml|json|toml|ini|env|properties|gradle|plist|lock|conf)$|(^|/)\.env", re.IGNORECASE)),
)
OTHER_CLASS = "code"
# The order the lead reads them in
CLASS_ORDER = ("account_money", "data", "ci", "config", OTHER_CLASS, "test", "docs")

# Lines a move changes without changing behaviour: imports, and lines of brackets or punctuation only
IMPORT_LINE = re.compile(r"^(import\b|from\s+\S+\s+import\b|export\s+.*\bfrom\b|using\s|#include\b|package\s|part(\s+of)?\s|require\()")
PUNCTUATION_LINE = re.compile(r"^[\s{}()\[\];,:]*$")
COMMENT_LINE = re.compile(r"^(#|//|/\*|\*|<!--|\"\"\"|''')")
MOVE_CLAIM = re.compile(r"\b(move[- ]only|moved only|only mov(ed|es)|pure move|no behaviou?r change)", re.IGNORECASE)
CODE_CONSULT_LINE = re.compile(r"code-consult:\s*found\s+\d+", re.IGNORECASE)
# What counts as shown proof in a pull request text
EVIDENCE_PATTERNS = (
    ("picture", re.compile(r"!\[[^\]]*\]\(|<img\s|user-attachments/")),
    ("run_link", re.compile(r"/actions/runs/\d+")),
    ("output_block", re.compile(r"^```", re.MULTILINE)),
    ("test_result", re.compile(r"\b\d+\s+(tests?\s+)?passed\b", re.IGNORECASE)),
)
LEFT_OVER_SHOWN = 40


def class_of(path: str, changed: list) -> str:
    for name, pattern in CLASS_PATTERNS:
        if pattern.search(path):
            return name
    return "data" if any(DATA_CHANGE_LINES.search(text) for text in changed) else OTHER_CLASS


def parse(diff: str) -> list:
    """[{path, removed: [(line number, text)], added: [...]}] of a diff made with --unified=0 --no-renames"""
    files: list = []
    old_number = new_number = 0
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            files.append({"path": line.rsplit(" b/", 1)[-1], "removed": [], "added": []})
            in_hunk = False
        elif line.startswith("@@"):
            found = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            old_number, new_number, in_hunk = int(found[1]), int(found[2]), True
        elif in_hunk and line.startswith("-"):
            files[-1]["removed"].append((old_number, line[1:]))
            old_number += 1
        elif in_hunk and line.startswith("+"):
            files[-1]["added"].append((new_number, line[1:]))
            new_number += 1
    return files


def file_rows(files: list) -> list:
    rows = [{"path": entry["path"], "class": class_of(entry["path"], [text for _, text in entry["removed"] + entry["added"]]),
             "added": len(entry["added"]), "removed": len(entry["removed"])} for entry in files]
    return sorted(rows, key=lambda row: (CLASS_ORDER.index(row["class"]), row["path"]))


def _lines_of(files: list, side: str) -> list:
    """(stripped text, path, line number) of every changed line that can carry behaviour or be a comment"""
    return [(text.strip(), entry["path"], number) for entry in files for number, text in entry[side]
            if text.strip() and not IMPORT_LINE.match(text.strip()) and not PUNCTUATION_LINE.match(text)]


def _unmatched(lines: list, other: list) -> list:
    """The lines that have no equal line on the other side (one for one)"""
    available = Counter(text for text, _, _ in other)
    left = []
    for text, path, number in lines:
        if available[text]:
            available[text] -= 1
        else:
            left.append({"path": path, "line": number, "text": text})
    return left


def left_over(files: list) -> dict:
    """What a move leaves over: removed lines never added back, added lines never removed; comments are only counted"""
    removed, added = _lines_of(files, "removed"), _lines_of(files, "added")
    sides = {"removed": _unmatched(removed, added), "added": _unmatched(added, removed)}
    comments = sum(1 for rows in sides.values() for row in rows if COMMENT_LINE.match(row["text"]))
    code = {name: [row for row in rows if not COMMENT_LINE.match(row["text"])] for name, rows in sides.items()}
    return {"removed_count": len(code["removed"]), "added_count": len(code["added"]), "comment_lines": comments,
            "removed": code["removed"][:LEFT_OVER_SHOWN], "added": code["added"][:LEFT_OVER_SHOWN]}


def pull_request_facts(title: str, body: str) -> dict:
    body = body or ""
    return {"claims_move_only": bool(MOVE_CLAIM.search(f"{title}\n{body}")),
            "has_code_consult_line": bool(CODE_CONSULT_LINE.search(body)),
            "evidence": [name for name, pattern in EVIDENCE_PATTERNS if pattern.search(body)]}
