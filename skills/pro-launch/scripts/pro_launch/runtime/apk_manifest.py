"""Package id of an APK, read from the binary AndroidManifest.xml inside it (AXML) — no SDK tool, so it works on every OS
manifest > package attribute. None when the file is not an APK or the manifest cannot be read (the caller then refuses, never guesses)
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

MANIFEST_ENTRY_NAME = "AndroidManifest.xml"
# Binary XML chunk types (frameworks/base/include/androidfw/ResourceTypes.h)
CHUNK_XML = 0x0003
CHUNK_STRING_POOL = 0x0001
CHUNK_START_ELEMENT = 0x0102
# String pool flag: strings are UTF-8 (else UTF-16)
POOL_UTF8_FLAG = 0x0100
# Value type of a string attribute
VALUE_TYPE_STRING = 0x03
NO_INDEX = -1
# Guards against a damaged file: most strings and attributes a manifest may claim
MAX_STRING_COUNT = 200_000
MAX_ATTRIBUTE_COUNT = 1_000
MANIFEST_ELEMENT_NAME = "manifest"
PACKAGE_ATTRIBUTE_NAME = "package"


def read_package_name(apk_path: Path) -> str | None:
    try:
        with zipfile.ZipFile(apk_path) as apk:
            manifest = apk.read(MANIFEST_ENTRY_NAME)
        return _package_of_manifest(manifest)
    except (OSError, KeyError, zipfile.BadZipFile, struct.error, IndexError, ValueError, UnicodeDecodeError, RuntimeError):
        return None


def _package_of_manifest(data: bytes) -> str | None:
    chunk_type, header_size, _ = struct.unpack_from("<HHI", data, 0)
    if chunk_type != CHUNK_XML:
        raise ValueError("not a binary manifest")
    strings: list[str] = []
    offset = header_size
    while offset + 8 <= len(data):
        chunk_type, _, chunk_size = struct.unpack_from("<HHI", data, offset)
        if chunk_size < 8:
            raise ValueError("damaged chunk")
        if chunk_type == CHUNK_STRING_POOL:
            strings = _read_string_pool(data, offset)
        elif chunk_type == CHUNK_START_ELEMENT and strings:
            package = _package_of_element(data, offset, strings)
            if package is not None:
                return package
        offset += chunk_size
    return None


def _package_of_element(data: bytes, offset: int, strings: list[str]) -> str | None:
    """The package attribute when this start element is <manifest>"""
    # Element header is 16 bytes, then: namespace · name · attribute start · attribute size · attribute count
    _, name_index, attribute_start, attribute_size, attribute_count = struct.unpack_from("<iiHHH", data, offset + 16)
    if name_index < 0 or strings[name_index] != MANIFEST_ELEMENT_NAME:
        return None
    if attribute_count > MAX_ATTRIBUTE_COUNT:
        raise ValueError("too many attributes")
    for position in range(attribute_count):
        attribute_offset = offset + 16 + attribute_start + position * attribute_size
        _, attribute_name, raw_value, _, _, value_type, value_data = struct.unpack_from("<iiiHBBI", data, attribute_offset)
        if attribute_name >= 0 and strings[attribute_name] == PACKAGE_ATTRIBUTE_NAME:
            index = raw_value if raw_value != NO_INDEX else (value_data if value_type == VALUE_TYPE_STRING else NO_INDEX)
            return strings[index] if index >= 0 else None
    return None


def _read_string_pool(data: bytes, pool_offset: int) -> list[str]:
    string_count, _, flags, strings_start = struct.unpack_from("<IIII", data, pool_offset + 8)
    if string_count > MAX_STRING_COUNT:
        raise ValueError("too many strings")
    is_utf8 = bool(flags & POOL_UTF8_FLAG)
    offsets = struct.unpack_from(f"<{string_count}I", data, pool_offset + 28)
    return [_read_pool_string(data, pool_offset + strings_start + offset, is_utf8) for offset in offsets]


def _read_pool_string(data: bytes, position: int, is_utf8: bool) -> str:
    if is_utf8:
        _, position = _read_utf8_length(data, position)       # characters
        byte_count, position = _read_utf8_length(data, position)
        return data[position:position + byte_count].decode("utf-8")
    character_count = struct.unpack_from("<H", data, position)[0]
    position += 2
    if character_count & 0x8000:
        character_count = ((character_count & 0x7FFF) << 16) | struct.unpack_from("<H", data, position)[0]
        position += 2
    return data[position:position + character_count * 2].decode("utf-16-le")


def _read_utf8_length(data: bytes, position: int) -> tuple[int, int]:
    """Length of a UTF-8 pool string: one byte, or two when the high bit is set > (length, next position)"""
    first = data[position]
    if first & 0x80:
        return ((first & 0x7F) << 8) | data[position + 1], position + 2
    return first, position + 1
