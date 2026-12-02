"""version.yml metadata.template.options reader for skill CLIs: one option block > flat dict

Standard library only (no PyYAML on closed networks), so it understands the shapes the docs use and no more:
  evidence:                         evidence: { level: block, kinds: [image, run_link] }
    level: block
    kinds: [image, run_link]        (or a block list of "- image" lines under kinds)
Canonical option list: src/core/options-schema.js
"""
from __future__ import annotations

import re

# Path from the file top to the options map
OPTIONS_PATH = ("metadata", "template", "options")


def _strip_comment(value: str) -> str:
    """Drop a trailing ' # comment' outside quotes"""
    quote = None
    for index, character in enumerate(value):
        if quote:
            if character == quote:
                quote = None
        elif character in "\"'":
            quote = character
        elif character == "#" and (index == 0 or value[index - 1].isspace()):
            return value[:index].rstrip()
    return value.strip()


def _split_top_level(body: str) -> list[str]:
    """'a: 1, b: [x, y]' > ['a: 1', 'b: [x, y]'] (commas inside quotes and brackets are kept)"""
    items, current, quote, depth = [], "", None, 0
    for character in body:
        if quote:
            quote = None if character == quote else quote
        elif character in "\"'":
            quote = character
        elif character in "[{":
            depth += 1
        elif character in "]}":
            depth -= 1
        elif character == "," and depth == 0:
            items.append(current)
            current = ""
            continue
        current += character
    items.append(current)
    return [item.strip() for item in items if item.strip()]


def to_scalar(raw: str):
    """YAML-ish scalar: quoted text, true/false, integer, [flow list], {flow map}, else plain text (empty > None)"""
    value = _strip_comment(raw).strip()
    if value.startswith("[") and value.endswith("]"):
        return [to_scalar(item) for item in _split_top_level(value[1:-1])]
    if value.startswith("{") and value.endswith("}"):
        return parse_flow_map(value[1:-1])
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    lowered = value.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value or None


def parse_flow_map(body: str) -> dict:
    """'a: 1, b: [x, y]' > {a: 1, b: [x, y]}"""
    result = {}
    for item in _split_top_level(body):
        key, separator, value = item.partition(":")
        if separator and key.strip():
            result[key.strip().strip("\"'")] = to_scalar(value)
    return result


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_skippable(line: str) -> bool:
    return not line.strip() or line.lstrip().startswith("#")


def read_block(text: str, path: tuple[str, ...]) -> dict | None:
    """Key path > dict of the last key's children (None when absent). Values: scalars, flow lists or maps, block lists"""
    lines = text.splitlines()
    start, indent = 0, -1
    for position, key in enumerate(path):
        found = None
        direct_child_indent = None
        for index in range(start, len(lines)):
            line = lines[index]
            if _is_skippable(line):
                continue
            line_indent = _indent_of(line)
            if line_indent <= indent:
                break   # left the parent block
            direct_child_indent = line_indent if direct_child_indent is None else direct_child_indent
            if line_indent != direct_child_indent:
                continue   # only direct children match, so a deeper key with the same name is never taken
            matched = re.match(rf"^\s*{re.escape(key)}:(.*)$", line)
            if not matched:
                continue
            rest = _strip_comment(matched.group(1))
            if position == len(path) - 1 and rest.startswith("{"):
                return parse_flow_map(rest.strip()[1:-1])   # one-line flow map on the last key
            if rest:
                return None   # a scalar where a map was expected
            found = (index, line_indent)
            break
        if not found:
            return None
        start, indent = found[0] + 1, found[1]
    return _read_children(lines[start:], indent)


def _read_children(lines: list[str], parent_indent: int) -> dict:
    """Direct children of a block: 'key: value' scalars, and '- item' block lists under an empty 'key:'"""
    children: dict = {}
    child_indent = None
    list_key = None
    for line in lines:
        if _is_skippable(line):
            continue
        line_indent = _indent_of(line)
        if line_indent <= parent_indent:
            break
        child_indent = child_indent if child_indent is not None else line_indent
        item = re.match(r"^\s*-\s+(.*)$", line)
        if list_key and item and line_indent >= child_indent:
            children[list_key].append(to_scalar(item.group(1)))
            continue
        matched = re.match(r"^\s*([A-Za-z_][\w-]*):(.*)$", line)
        if line_indent == child_indent and matched:
            value = to_scalar(matched.group(2))
            list_key = matched.group(1) if value is None else None
            children[matched.group(1)] = [] if value is None else value
    return {key: (None if value == [] else value) for key, value in children.items()}


def read_template_option(text: str, name: str) -> dict | None:
    """metadata.template.options.<name> map from version.yml text (None when absent)"""
    return read_block(text or "", OPTIONS_PATH + (name,))
