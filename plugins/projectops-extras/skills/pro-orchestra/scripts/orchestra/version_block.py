"""Line-based reader and writer for one nested block of version.yml (no YAML dependency)
Only the named block is parsed and rewritten; every other line, the line endings and a BOM stay as they are
The text of the block itself is read and written by yaml_subset (comments inside the block are not kept on write)
"""
from __future__ import annotations

import contextlib
import os
import re
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from .yaml_subset import (INDENT_STEP, KEY_LINE_PATTERN, NULL_WORDS, VersionYmlFormatError, parse_block, parse_key,
                          parse_scalar, render_mapping, strip_comment)

BYTE_ORDER_MARK = "\ufeff"


@dataclass(frozen=True)
class _Span:
    key_line: Optional[int]  # index of the "key:" line; None for the whole file
    indent: int              # indent of the key line; -1 for the whole file
    start: int               # first line of the body
    end: int                 # one past the body (lines before the next key at the same or an outer level)
    inline_value: str        # text after "key:" on the key line, comment removed


# Reading

def read_block(path: Path, key_path: Sequence[str]) -> dict:
    """Mapping under key_path (e.g. metadata > template > options > orchestra); {} when the block is absent"""
    lines, _has_mark = _read_lines(Path(path))
    try:
        span, missing = _descend(lines, tuple(key_path))
    except _CannotDescendError:
        return {}
    if missing:
        return {}
    if span.inline_value not in NULL_WORDS:
        if parse_scalar(span.inline_value) == {}:
            return {}
        raise VersionYmlFormatError(f"{key_path[-1]} holds an inline value; write it as a block of indented lines")
    return parse_block(_significant_entries(lines, span.start, span.end))


def _read_lines(path: Path) -> tuple:
    """(lines each keeping its own line ending, has byte order mark)"""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise VersionYmlFormatError(f"{path} is not UTF-8 text: {error}") from error
    has_mark = text.startswith(BYTE_ORDER_MARK)
    if has_mark:
        text = text[len(BYTE_ORDER_MARK):]
    return re.findall(r"[^\n]*\n|[^\n]+", text), has_mark


def _parse_line(raw: str) -> Optional[tuple]:
    """(indent, text) of a line with content; None for a blank or comment-only line"""
    content = raw.rstrip("\r\n")
    text = content.strip()
    if not text or text.startswith("#"):
        return None
    return len(content) - len(content.lstrip(" ")), text


def _significant_entries(lines: list, start: int, end: int) -> list:
    return [parsed for parsed in (_parse_line(line) for line in lines[start:end]) if parsed is not None]


class _CannotDescendError(VersionYmlFormatError):
    """A key on the way holds an inline value, so nothing can live under it"""


def _descend(lines: list, key_path: tuple) -> tuple:
    """(deepest span found, keys still missing below it)"""
    span = _Span(None, -1, 0, len(lines), "")
    for position, key in enumerate(key_path):
        if span.inline_value:
            raise _CannotDescendError(f"{key_path[position - 1]} holds an inline value, so {key} cannot go under it")
        child = _find_child(lines, span, key)
        if child is None:
            return span, key_path[position:]
        span = child
    return span, ()


def _find_child(lines: list, parent: _Span, key: str) -> Optional[_Span]:
    """Direct child `key` of the parent body: its key line and the lines it owns"""
    children_indent = None
    for index in range(parent.start, parent.end):
        parsed = _parse_line(lines[index])
        if parsed is None:
            continue
        indent, text = parsed
        if children_indent is None:
            if indent <= parent.indent:
                return None
            children_indent = indent
        if indent != children_indent:
            continue
        matched = KEY_LINE_PATTERN.match(text)
        if matched and parse_key(matched.group("key")) == key:
            return _Span(index, indent, index + 1, _body_end(lines, index + 1, parent.end, indent),
                         strip_comment(matched.group("rest") or "").strip())
    return None


def _body_end(lines: list, start: int, limit: int, key_indent: int) -> int:
    """First line after start that holds content at the key's indent or less (the next key), else limit"""
    for index in range(start, limit):
        parsed = _parse_line(lines[index])
        if parsed is not None and parsed[0] <= key_indent:
            return index
    return limit


def _children_indent(lines: list, parent: _Span) -> Optional[int]:
    for index in range(parent.start, parent.end):
        parsed = _parse_line(lines[index])
        if parsed is not None:
            return parsed[0] if parsed[0] > parent.indent else None
    return None


def _last_content_index(lines: list, start: int, end: int) -> Optional[int]:
    for index in range(end - 1, start - 1, -1):
        if _parse_line(lines[index]) is not None:
            return index
    return None



# Writing

def write_block(path: Path, key_path: Sequence[str], mapping: dict) -> None:
    """Replace (or add, with the levels above it) the block at key_path; the rest of the file is written back unchanged
    Whole file > temp file > os.replace, so a crash leaves the old file; the caller holds the lock
    """
    path = Path(path)
    lines, has_mark = _read_lines(path)
    key_path = tuple(key_path)
    newline = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    span, missing = _descend(lines, key_path)
    if missing:
        insert_at, indent = _insertion_point(lines, span)
        _insert_lines(lines, insert_at, _nest(missing, mapping), indent, _level_step(lines, span), newline)
    else:
        _replace_block(lines, span, key_path[-1], mapping, newline)
    text = (BYTE_ORDER_MARK if has_mark else "") + "".join(lines)
    _write_atomically(path, text.encode("utf-8"))


def _insertion_point(lines: list, parent: _Span) -> tuple:
    """(line index, indent) for a new child at the end of the parent body"""
    if parent.key_line is None:
        return len(lines), 0
    last = _last_content_index(lines, parent.start, parent.end)
    indent = _children_indent(lines, parent)
    return (parent.start if last is None else last + 1), (parent.indent + INDENT_STEP if indent is None else indent)


def _nest(missing: tuple, mapping: dict) -> dict:
    nested = mapping
    for key in reversed(missing):
        nested = {key: nested}
    return nested


def _level_step(lines: list, parent: _Span) -> int:
    """Spaces per level the file already uses under parent (so new lines match 4-space files), else INDENT_STEP"""
    indent = _children_indent(lines, parent)
    return INDENT_STEP if indent is None or parent.key_line is None else indent - parent.indent


def _insert_lines(lines: list, index: int, mapping: dict, indent: int, step: int, newline: str) -> None:
    if index > 0 and not lines[index - 1].endswith("\n"):
        lines[index - 1] += newline  # the old last line had no line ending
    lines[index:index] = render_mapping(mapping, indent, newline, step)


def _replace_block(lines: list, span: _Span, key: str, mapping: dict, newline: str) -> None:
    """Rewrite the key line and its body; a trailing comment on the key line is kept when the line has no inline value"""
    last = _last_content_index(lines, span.start, span.end)
    stop = span.key_line + 1 if last is None else last + 1
    if not mapping or span.inline_value:
        replacement = render_mapping({key: mapping}, span.indent, newline)
    else:
        step = _level_step(lines, span)
        key_line = lines[span.key_line] if lines[span.key_line].endswith("\n") else lines[span.key_line] + newline
        replacement = [key_line] + render_mapping(mapping, span.indent + step, newline, step)
    lines[span.key_line:stop] = replacement


def _write_atomically(path: Path, content: bytes) -> None:
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temporary, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise
