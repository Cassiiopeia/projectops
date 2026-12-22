"""diff: check only the changes > suspected stale comments, new comment issues, rewritten existing comments, reuse candidates for new definitions, new naming issues

Compares: --base commit <-> working tree (staged, unstaged and untracked new files included)
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import code_smells
from .source_files import (classify_lines, comment_blocks, is_generated_file, iter_source_files,
                           language_of, split_identifier_words)

HUNK_HEADER_PATTERN = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
# Definition lines (function, method, class) — per language; the name is the first captured group
DEFINITION_PATTERNS = {
    "python": re.compile(r"^\s*(?:async\s+)?def\s+(\w+)|^\s*class\s+(\w+)"),
    "javascript": re.compile(
        r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)"
        r"|^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>"
        r"|^\s*(?:export\s+)?(?:default\s+)?class\s+(\w+)"),
    "slash_typed": re.compile(
        r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|private|protected|static|final|abstract|override|async|"
        r"sealed|base|external|factory|synchronized|default)\s+)*(?:class|enum|interface|mixin|record)\s+(\w+)"
        r"|^\s*(?:(?:public|private|protected|static|final|abstract|override|synchronized|default)\s+)*"
        r"(?!(?:if|for|while|switch|return|catch|new|else|throw|await|super|this)\b)[\w<>\[\],?.]+\s+(\w+)\s*\([^;]*$"),
}
DEFINITION_PATTERNS["typescript"] = DEFINITION_PATTERNS["javascript"]
for _language in ("dart", "java", "kotlin"):
    DEFINITION_PATTERNS[_language] = DEFINITION_PATTERNS["slash_typed"]
# Stale comment search: comment blocks within this many lines above a changed line
STALE_COMMENT_LOOKBACK_LINES = 3
# Reuse candidates: name-word overlap ratio (Jaccard) at least this, up to 3 candidates
REUSE_SIMILARITY_THRESHOLD = 0.5
REUSE_CANDIDATE_LIMIT = 3
# Restating comment: a one-line comment whose words all but one appear in the next code line (at least this many shared)
RESTATING_MIN_SHARED_WORDS = 2
WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*")
RESTATING_SKIPPED_WORDS = {"a", "an", "the", "to", "of", "in", "on", "at", "by", "for", "from", "with", "and", "or", "if",
                           "is", "are", "be", "it", "its", "this", "that", "as", "into", "then", "here", "now", "we"}


def review_diff(root: Path, base: str, limit: int) -> dict:
    changed = _changed_files(root, base)
    if changed is None:
        return {"ok": False, "code": "git_failed", "summary": f"git diff failed (base={base})",
                "next": "Check that this is a git repo and that --base is an existing commit"}
    report = {key: [] for key in ("stale_comment_suspects", "added_comment_problems", "rewritten_existing_comments",
                                  "new_definitions", "new_boolean_names", "new_naming_problems")}
    definition_index = None

    for relative, added_lines, removed_texts in changed:
        language = language_of(relative)
        absolute = root / relative
        if not language or is_generated_file(relative) or not absolute.exists():
            continue
        text = absolute.read_text(encoding="utf-8", errors="replace")
        classified = classify_lines(text, language)
        comment_line_numbers = {n for n, kind, _ in classified if kind == "comment"}
        changed_code = sorted(n for n in added_lines if n not in comment_line_numbers)
        lines = text.splitlines()

        # Stale and rewritten comments only for existing files (every line of a new file is an addition)
        is_new_file = not removed_texts and len(added_lines) >= len(lines)
        if not is_new_file:
            report["stale_comment_suspects"] += _stale_comments(relative, classified, added_lines, changed_code, language, lines)
            report["rewritten_existing_comments"] += _rewritten_comments(relative, classified, added_lines, removed_texts, changed_code)
        report["added_comment_problems"] += _added_comment_problems(relative, classified, added_lines, lines)

        # New definitions > reuse candidates (index built once, on first need)
        removed_names = {_definition_name(t, language) for t in removed_texts} - {None}
        for number in added_lines:
            name = _definition_name(lines[number - 1], language)
            if not name or name in removed_names:
                continue
            if definition_index is None:
                definition_index = _definition_index(root)
            report["new_definitions"].append({"path": relative, "line": number, "name": name,
                                              "similar_existing": _similar(name, relative, definition_index)})
        for number in changed_code:
            line = lines[number - 1]
            for name in code_smells.boolean_names_in_line(line, language):
                report["new_boolean_names"].append({"path": relative, "line": number, "name": name})
            for kind, name, word in code_smells.naming_findings_in_line(line, language):
                report["new_naming_problems"].append({"path": relative, "line": number, "kind": kind, "name": name, "word": word})

    counts = {key: len(items) for key, items in report.items()}
    return {"base": base, "files_changed": len(changed), "counts": counts,
            **{key: items[:limit] for key, items in report.items()},
            "summary": f"changed files {len(changed)}: stale comment suspects {counts['stale_comment_suspects']}, "
                       f"new comment problems {counts['added_comment_problems']}, rewritten existing comments {counts['rewritten_existing_comments']}, "
                       f"new definitions {counts['new_definitions']}"}


def _changed_files(root: Path, base: str):
    """[(relative path, set of added line numbers, list of removed line texts)] — None on failure"""
    try:
        diff = subprocess.run(["git", "-C", str(root), "diff", "--no-color", "--relative", "--unified=0", base, "--", "."],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
        untracked = subprocess.run(["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    files, current, new_line = [], None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            current = None if path == "/dev/null" else (path[2:] if path.startswith("b/") else path, set(), [])
            if current:
                files.append(current)
        elif raw.startswith("@@") and current:
            match = HUNK_HEADER_PATTERN.match(raw)
            new_line = int(match.group(2)) if match else 0
        elif current and raw.startswith("+") and not raw.startswith("+++"):
            current[1].add(new_line)
            new_line += 1
        elif current and raw.startswith("-") and not raw.startswith("---"):
            current[2].append(raw[1:])
    for path in untracked.splitlines():
        absolute = root / path
        if absolute.is_file() and language_of(path):
            line_count = len(absolute.read_text(encoding="utf-8", errors="replace").splitlines())
            files.append((path, set(range(1, line_count + 1)), []))
    return files


def _stale_comments(relative, classified, added_lines, changed_code, language, lines):
    """Comment block right above changed code, and the doc comment of the definition wrapping the changed body — suspect if left unchanged"""
    suspects, reported = [], set()
    blocks = [(start, length, content) for start, length, content in comment_blocks(classified)]
    block_ending_at = {start + length - 1: (start, length, content) for start, length, content in blocks}
    for number in changed_code:
        for distance in range(1, STALE_COMMENT_LOOKBACK_LINES + 1):
            block = block_ending_at.get(number - distance)
            if block:
                _add_suspect(suspects, reported, relative, block, added_lines, number, "comment_above_changed_code")
                break
            if number - distance in changed_code:
                break
        definition_line = _enclosing_definition(lines, number, language)
        if definition_line and definition_line not in added_lines:
            block = block_ending_at.get(definition_line - 1)
            if block:
                _add_suspect(suspects, reported, relative, block, added_lines, number, "doc_of_changed_definition")
    return suspects


def _add_suspect(suspects, reported, relative, block, added_lines, changed_line, reason):
    start, length, content = block
    if start in reported or any(n in added_lines for n in range(start, start + length)):
        return
    reported.add(start)
    suspects.append({"path": relative, "comment_line": start, "comment_length": length, "changed_line": changed_line,
                     "reason": reason, "comment": " / ".join(content)[:200]})


def _enclosing_definition(lines, number, language) -> int | None:
    pattern = DEFINITION_PATTERNS.get(language)
    for candidate in range(number - 1, 0, -1):
        if pattern and pattern.match(lines[candidate - 1]):
            return candidate
    return None


def _added_comment_problems(relative, classified, added_lines, lines):
    problems = []
    code_numbers = [number for number, kind, _ in classified if kind == "code"]
    for start, length, content in comment_blocks(classified):
        added = [n for n in range(start, start + length) if n in added_lines]
        if not added:
            continue
        kinds = sorted({k for text in content for k in code_smells.comment_phrase_findings(text)})
        if length >= code_smells.LONG_COMMENT_BLOCK_LINES:
            kinds.append("long_block")
        next_code = next((lines[number - 1] for number in code_numbers if number >= start + length), None)
        if length == 1 and next_code is not None and _restates(content[0], next_code):
            kinds.append("restates_next_line")
        if kinds:
            problems.append({"path": relative, "line": start, "length": length, "kinds": kinds, "comment": " / ".join(content)[:200]})
    return problems


def _restates(comment: str, code: str) -> bool:
    """The comment only says what the line below says: all but one of its words are in that line (docstrings skipped)"""
    if comment.startswith(('"""', "'''")):
        return False
    words = _content_words(comment)
    shared = words & _content_words(code)
    return len(shared) >= RESTATING_MIN_SHARED_WORDS and len(shared) >= len(words) - 1


def _content_words(text: str) -> set:
    words = set()
    for token in WORD_PATTERN.findall(text):
        for word in split_identifier_words(token):
            word = word[:-1] if len(word) > 3 and word.endswith("s") else word
            if word not in RESTATING_SKIPPED_WORDS:
                words.add(word)
    return words


def _rewritten_comments(relative, classified, added_lines, removed_texts, changed_code):
    """Blocks where only the comment changed and nearby code did not (do not rewrite comments on untouched code — §7.6)"""
    removed_comments = [t.strip() for t in removed_texts if t.strip().startswith(("//", "#", "/*", "*", '"""'))]
    if not removed_comments:
        return []
    rewritten = []
    for start, length, content in comment_blocks(classified):
        block_lines = range(start, start + length)
        if not any(n in added_lines for n in block_lines):
            continue
        # If code right above or below the comment block changed, it is a comment edit for that code (normal)
        if any(start - 1 <= n <= start + length for n in changed_code):
            continue
        rewritten.append({"path": relative, "line": start, "comment": " / ".join(content)[:200]})
    return rewritten


def _definition_name(line: str, language: str) -> str | None:
    pattern = DEFINITION_PATTERNS.get(language)
    match = pattern.match(line) if pattern else None
    return next((g for g in match.groups() if g), None) if match else None


def _definition_index(root: Path) -> list[tuple[str, str, int]]:
    index = []
    for relative, language, text in iter_source_files(root):
        for number, line in enumerate(text.splitlines(), start=1):
            name = _definition_name(line, language)
            if name and len(name) > 2:
                index.append((name, relative, number))
    return index


def _similar(name: str, own_path: str, index) -> list[dict]:
    words = set(split_identifier_words(name))
    if not words:
        return []
    scored = []
    for other, path, number in index:
        if path == own_path and other == name:
            continue
        other_words = set(split_identifier_words(other))
        overlap = len(words & other_words) / len(words | other_words)
        if other == name or (overlap >= REUSE_SIMILARITY_THRESHOLD and len(words & other_words) >= 2):
            scored.append((overlap, {"name": other, "path": path, "line": number}))
    scored.sort(key=lambda item: -item[0])
    return [item for _, item in scored[:REUSE_CANDIDATE_LIMIT]]
