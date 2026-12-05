"""Backup of config.json before the orchestra section is rewritten: a private copy beside the file
Name: config.json.bak-pro-orchestra-<UTC yyyymmddhhmmss>-<4 hex>, the same folder and mode as pro-gbrain's registry backup
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

BACKUP_INFIX = ".bak-pro-orchestra-"
# config.json can hold tokens: the copy is private like the file
PRIVATE_FILE_MODE = 0o600
# Random hex after the second, so two saves in the same second keep two backups
BACKUP_RANDOM_HEX_LENGTH = 4


def backup_before_write(config_file: Path) -> Optional[Path]:
    """Copy the file as it is now (bytes, mode 0600); the copy's path, or None when there is no file yet"""
    try:
        content = config_file.read_bytes()
    except FileNotFoundError:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    backup_file = config_file.with_name(f"{config_file.name}{BACKUP_INFIX}{stamp}-{uuid.uuid4().hex[:BACKUP_RANDOM_HEX_LENGTH]}")
    # O_EXCL: a name that exists is never overwritten; the mode is set at creation, so the copy is never readable wider
    file_descriptor = os.open(backup_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE_MODE)
    with os.fdopen(file_descriptor, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    return backup_file


def backup_files(config_file: Path) -> list:
    """Backups beside the file, oldest first by name"""
    try:
        return sorted(config_file.parent.glob(f"{config_file.name}{BACKUP_INFIX}*"))
    except OSError:
        return []
