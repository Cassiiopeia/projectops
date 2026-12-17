"""Record of files uploaded to an issue (sha256 only): a clean-up offers a capture only when it is in here."""
from __future__ import annotations

import hashlib
import json
import time

from common import projectops_paths as paths

RECORD_FILE_NAME = "uploads.jsonl"


def record_upload(data: bytes, repository: str) -> None:
    """Append one line; a record that cannot be written never fails the upload"""
    line = json.dumps({"sha256": hashlib.sha256(data).hexdigest(), "repository": repository,
                       "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    try:
        target = paths.work_dir("github") / RECORD_FILE_NAME
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as record:
            record.write(line + "\n")
    except OSError:
        pass


def uploaded_hashes() -> set[str]:
    try:
        lines = (paths.work_dir("github", should_migrate=False) / RECORD_FILE_NAME).read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    hashes = set()
    for line in lines:
        try:
            hashes.add(json.loads(line)["sha256"])
        except (ValueError, KeyError, TypeError):
            continue
    return hashes
