"""The outside address of one mockup session: record it for the server, close it. Stdlib only: the detached server imports it too
Record: {state_dir}/outside-link.json {"host", "url", "port"}. The server accepts that host only while the record exists
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tunnel import opening  # noqa: E402

OUTSIDE_LINK_FILE_NAME = "outside-link.json"


def read(state_dir: Path) -> dict | None:
    try:
        record = json.loads((state_dir / OUTSIDE_LINK_FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) and record.get("host") else None


def write(state_dir: Path, url: str, port: int) -> None:
    record = {"host": urllib.parse.urlparse(url).hostname, "url": url, "port": port}
    temporary = state_dir / (OUTSIDE_LINK_FILE_NAME + ".tmp")
    temporary.write_text(json.dumps(record), encoding="utf-8")
    os.replace(temporary, state_dir / OUTSIDE_LINK_FILE_NAME)


def close(state_dir: Path) -> bool:
    """Forget the record first (the server refuses the host at once) > stop the tunnel of that port. True when one was recorded"""
    record = read(state_dir)
    (state_dir / OUTSIDE_LINK_FILE_NAME).unlink(missing_ok=True)
    if record is None:
        return False
    opening.stop_port(int(record.get("port") or 0))
    return True
