"""What a bridge wrote into one profile, so removal touches only files and entries that still match.
~/.projectops/work/gbrain/harnesses/<harness>/<sha1 of profile path>.json: harness, profile, written_at, files[path, sha256], mcp_entry"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from .. import common


def file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def receipt_path(harness: str, profile: Path) -> Path:
    key = hashlib.sha1(str(profile.resolve()).encode("utf-8")).hexdigest()
    return common.state_directory() / "harnesses" / harness / f"{key}.json"


def read(harness: str, profile: Path) -> dict | None:
    return common.read_json(receipt_path(harness, profile))


def write(harness: str, profile: Path, files: list[Path], mcp_entry: dict | None) -> Path:
    path = receipt_path(harness, profile)
    common.write_private_json(path, {
        "harness": harness, "profile": str(profile.resolve()), "written_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "files": [{"path": str(file), "sha256": file_sha256(file)} for file in files],
        "mcp_entry": mcp_entry,
    })
    return path


def delete(harness: str, profile: Path) -> None:
    receipt_path(harness, profile).unlink(missing_ok=True)


def owned_files(receipt: dict | None) -> set[str]:
    """Recorded files that still hold exactly what the bridge wrote"""
    if not receipt:
        return set()
    return {item["path"] for item in receipt.get("files") or []
            if item.get("sha256") and file_sha256(Path(item["path"])) == item["sha256"]}
