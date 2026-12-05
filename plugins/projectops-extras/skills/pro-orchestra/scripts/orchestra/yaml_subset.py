"""The small YAML subset the orchestra block uses: parsing indented lines into a mapping and rendering a mapping back
Supported: nested mappings, scalars, flow lists, block lists of scalars; JSON text is valid for every value this module writes
"""
from __future__ import annotations

import json
import re

# Spaces per nesting level for lines this module writes
INDENT_STEP = 2
# One line of a mapping: key (bare, "double" or 'single' quoted), then ":" at the end or followed by whitespace + value
KEY_LINE_PATTERN = re.compile(r"""^(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[A-Za-z0-9_][A-Za-z0-9_.\-]*)\s*:(?:\s+(?P<rest>.*))?$""")
BARE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")
INTEGER_PATTERN = re.compile(r"^[-+]?\d+$")
FLOAT_PATTERN = re.compile(r"^[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?$")
# Inline values that mean "no value" after a key
NULL_WORDS = ("", "~", "null", "Null", "NULL")


class VersionYmlFormatError(Exception):
    """The file or the block uses something this reader does not handle: reported, never guessed or overwritten"""


# Parsing

def parse_block(entries: list) -> dict:
    """Mapping from (indent, text) entries of content lines, the first entry setting the indent of the top level"""
    if not entries:
        return {}
    mapping, position = _parse_mapping(entries, 0, entries[0][0])
    if position < len(entries):
        raise VersionYmlFormatError(f"unexpected indentation near: {entries[position][1]}")
    return mapping


def _parse_mapping(entries: list, position: int, indent: int) -> tuple:
    mapping: dict = {}
    while position < len(entries):
        line_indent, text = entries[position]
        if line_indent < indent:
            break
        matched = KEY_LINE_PATTERN.match(text)
        if line_indent > indent or not matched:
            raise VersionYmlFormatError(f"cannot read this line: {text}")
        key = parse_key(matched.group("key"))
        inline_value = strip_comment(matched.group("rest") or "").strip()
        position += 1
        if inline_value:
            mapping[key] = parse_scalar(inline_value)
            continue
        next_entry = entries[position] if position < len(entries) else None
        if next_entry and _is_list_item(next_entry[1]) and next_entry[0] >= indent:
            mapping[key], position = _parse_block_list(entries, position, next_entry[0])
        elif next_entry and next_entry[0] > indent:
            mapping[key], position = _parse_mapping(entries, position, next_entry[0])
        else:
            mapping[key] = None
    return mapping, position


def _is_list_item(text: str) -> bool:
    return text == "-" or text.startswith("- ")


def _parse_block_list(entries: list, position: int, indent: int) -> tuple:
    items = []
    while position < len(entries) and entries[position][0] == indent and _is_list_item(entries[position][1]):
        item_text = strip_comment(entries[position][1][1:]).strip()
        if KEY_LINE_PATTERN.match(item_text):
            raise VersionYmlFormatError(f"lists of mappings are not supported: {item_text}")
        items.append(parse_scalar(item_text))
        position += 1
    return items, position


def parse_key(text: str) -> str:
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'"):
        return text[1:-1].replace("''", "'")
    return text


def parse_scalar(text: str):
    text = text.strip()
    if text.startswith('"'):
        try:
            return json.loads(text)
        except ValueError as error:
            raise VersionYmlFormatError(f"cannot read this quoted text: {text}") from error
    if text.startswith("'"):
        if len(text) < 2 or not text.endswith("'"):
            raise VersionYmlFormatError(f"cannot read this quoted text: {text}")
        return text[1:-1].replace("''", "'")
    if text.startswith("["):
        return _parse_flow_list(text)
    if text.startswith("{"):
        if text.replace(" ", "") == "{}":
            return {}
        raise VersionYmlFormatError(f"inline mappings are not supported: {text}")
    if text in NULL_WORDS:
        return None
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    if INTEGER_PATTERN.match(text):
        return int(text)
    if FLOAT_PATTERN.match(text):
        return float(text)
    return text


def _parse_flow_list(text: str) -> list:
    if not text.endswith("]"):
        raise VersionYmlFormatError(f"cannot read this list: {text}")
    inner = text[1:-1].strip()
    if not inner:
        return []
    items = [item.strip() for item in _split_flow_items(inner)]
    if items and items[-1] == "":
        items.pop()  # trailing comma
    return [parse_scalar(item) for item in items]


def _split_flow_items(inner: str) -> list:
    """Split at commas outside quotes and nested brackets"""
    items, current, depth, quote, index = [], [], 0, None, 0
    while index < len(inner):
        char = inner[index]
        if quote:
            current.append(char)
            if char == "\\" and quote == '"' and index + 1 < len(inner):
                index += 1
                current.append(inner[index])
            elif char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char == "," and depth == 0:
            items.append("".join(current))
            current = []
        else:
            depth += char == "["
            depth -= char == "]"
            current.append(char)
        index += 1
    items.append("".join(current))
    return items


def strip_comment(text: str) -> str:
    """Text without a trailing `# comment` (a # inside quotes or glued to a word stays)"""
    quote, index = None, 0
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\" and quote == '"':
                index += 1
            elif char == quote == "'" and text[index + 1:index + 2] == "'":
                index += 1  # '' is a quote inside single quotes
            elif char == quote:
                quote = None
        elif char in "\"'" and (index == 0 or text[index - 1] in " [,"):
            quote = char
        elif char == "#" and (index == 0 or text[index - 1].isspace()):
            return text[:index]
        index += 1
    return text



# Rendering

def render_mapping(mapping: dict, indent: int, newline: str, step: int = INDENT_STEP) -> list:
    """Lines for a mapping; each nesting level is indented by step more spaces"""
    rendered = []
    padding = " " * indent
    for key, value in mapping.items():
        if isinstance(value, dict) and value:
            rendered.append(f"{padding}{_render_key(key)}:{newline}")
            rendered.extend(render_mapping(value, indent + step, newline, step))
        else:
            rendered.append(f"{padding}{_render_key(key)}: {_render_value(value)}{newline}")
    return rendered


def _render_key(key) -> str:
    if not isinstance(key, str) or not key:
        raise VersionYmlFormatError(f"keys must be non-empty text: {key!r}")
    return key if BARE_KEY_PATTERN.match(key) else json.dumps(key, ensure_ascii=False)


def _render_value(value) -> str:
    """JSON text is valid YAML for scalars and flow lists; lists of lists or mappings cannot be read back, so they are refused"""
    if isinstance(value, list) and any(isinstance(item, (list, dict)) for item in value):
        raise VersionYmlFormatError("lists may hold only text, numbers, booleans and null")
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError) as error:
        raise VersionYmlFormatError(f"cannot write this value: {value!r}") from error

