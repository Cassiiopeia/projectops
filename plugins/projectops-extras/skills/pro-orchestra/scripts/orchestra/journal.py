"""Append-only entries of one run in a JSON file readable by the user only: the lead's notes and the lead's inbox
Each entry is short and free of secrets; files change under their lock and are replaced whole
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Union

from . import store, style_guard
from .leases import now_text
from .refusal import Refusal

PRIVATE_FILE_MODE = 0o600


def text_refusal(text, max_characters: int) -> Optional[Refusal]:
    """bad_text (empty), text_too_long or sensitive_text; None when the entry may be kept"""
    if not isinstance(text, str) or not text.strip():
        return Refusal("bad_text")
    if len(text.strip()) > max_characters:
        return Refusal("text_too_long", {"max_characters": max_characters})
    kind = style_guard.sensitive_kind(text)
    return Refusal("sensitive_text", {"kind": kind, "fragment": style_guard.masked_match(text)}) if kind else None


def entries(path: Path) -> list:
    saved = store.read_json_locked(path, {}).get("entries") if Path(path).is_file() else None
    return [entry for entry in saved or [] if isinstance(entry, dict)]


def change(path: Path, apply: Callable[[list], object]) -> object:
    """apply(entries) under the file's lock, then the file is written back"""
    with store.locked(path):
        saved = store.read_json(path, {})
        current = saved.get("entries") if isinstance(saved.get("entries"), list) else []
        outcome = apply(current)
        store.write_json(path, {"entries": current}, PRIVATE_FILE_MODE)
        return outcome


def append(path: Path, id_prefix: str, fields: dict) -> str:
    def add(current: list) -> str:
        entry_id = f"{id_prefix}{len(current) + 1}"
        current.append({"id": entry_id, "time": now_text(), **fields})
        return entry_id

    return change(path, add)
