"""Backup of config.json before the orchestra section is rewritten: a private copy beside the file, the newest few kept
Name: config.json.bak-pro-orchestra-<UTC yyyymmddhhmmss>-<4 hex>, the same folder and mode as pro-gbrain's registry backup
"""
from __future__ import annotations

import contextlib
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

BACKUP_INFIX = ".bak-pro-orchestra-"
# config.json can hold tokens: the copy is private like the file
PRIVATE_FILE_MODE = 0o600
# Random hex after the second, so two saves in the same second keep two backups
BACKUP_RANDOM_HEX_LENGTH = 4
# Backups kept after a save (older ones this skill made are deleted)
BACKUPS_KEPT = 5
# Exact name tail this skill writes: only such files are ever deleted
BACKUP_SUFFIX_PATTERN = re.compile(r"\d{14}-[0-9a-f]{%d}" % BACKUP_RANDOM_HEX_LENGTH)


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
    _delete_old_backups(config_file)
    return backup_file


def backup_files(config_file: Path) -> list:
    """Backups beside the file, oldest first by name"""
    try:
        return sorted(config_file.parent.glob(f"{config_file.name}{BACKUP_INFIX}*"))
    except OSError:
        return []


def _delete_old_backups(config_file: Path) -> None:
    """Keep the newest BACKUPS_KEPT of this skill's backups beside the file; a file that cannot be deleted stays"""
    prefix = f"{config_file.name}{BACKUP_INFIX}"
    own_backups = [path for path in backup_files(config_file)
                   if path.is_file() and BACKUP_SUFFIX_PATTERN.fullmatch(path.name[len(prefix):])]
    for old_backup in own_backups[:-BACKUPS_KEPT]:
        with contextlib.suppress(OSError):
            old_backup.unlink()
