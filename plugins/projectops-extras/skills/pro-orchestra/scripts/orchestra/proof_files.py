"""What code can see in the files a report names: missing ones, identical pictures, files older than the work"""
from __future__ import annotations

import hashlib
from pathlib import Path

from .leases import parse_timestamp

PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp")
CHUNK_BYTES = 1024 * 1024


def resolve(paths: list) -> list:
    """Full paths as the reporting worker sees them"""
    return [str(Path(path).expanduser().resolve()) for path in paths]


def examine(paths: list, first_claimed_at) -> dict:
    """{files: [{name, sha256}], missing: [...], identical: [[...]], stale: [...]}; folders are only checked to exist"""
    started = parse_timestamp(first_claimed_at)
    files, missing, stale, pictures = [], [], [], {}
    for path in map(Path, dict.fromkeys(paths)):
        if not path.exists():
            missing.append(str(path))
            continue
        if not path.is_file():
            continue
        digest = _digest(path)
        files.append({"name": str(path), "sha256": digest})
        if path.suffix.lower() in PICTURE_SUFFIXES:
            pictures.setdefault(digest, []).append(str(path))
        if started is not None and path.stat().st_mtime < int(started.timestamp()):
            stale.append(str(path))
    return {"files": files, "missing": missing, "stale": stale,
            "identical": [names for names in pictures.values() if len(names) > 1]}


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()
