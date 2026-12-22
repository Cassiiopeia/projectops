"""Size measurement: free space, folder size (virtual mounts and other volumes excluded)"""
from __future__ import annotations

import ctypes
import os
import shutil
import sys
import time
from pathlib import Path

from . import shell

BYTES_PER_GIGABYTE = 1024 ** 3
# Concurrent measurements (du waits on disk, so parallel is faster)
MEASURE_WORKERS = 6
# Time limit per folder (seconds) — past it, the count so far + is_partial
FOLDER_MEASURE_SECONDS = 120


def to_gigabytes(byte_count: int | None) -> float | None:
    return None if byte_count is None else round(byte_count / BYTES_PER_GIGABYTE, 2)


def free_space(path: str | None = None) -> dict:
    """Total, used and free space of the volume holding home"""
    target = path or str(Path.home())
    usage = shutil.disk_usage(target)
    return {"volume_of": target, "total_gb": to_gigabytes(usage.total), "used_gb": to_gigabytes(usage.used),
            "free_gb": to_gigabytes(usage.free), "used_percent": round(usage.used * 100 / usage.total, 1)}


def free_bytes(path: str | None = None) -> int:
    return shutil.disk_usage(path or str(Path.home())).free


def is_other_volume(path: Path) -> bool:
    """Mount points (device virtual filesystems, etc.) are not counted as local usage"""
    try:
        return os.path.ismount(path) or path.stat().st_dev != path.parent.stat().st_dev
    except OSError:
        return False


def folder_bytes(path: Path, max_seconds: int = FOLDER_MEASURE_SECONDS) -> tuple[int | None, bool]:
    """Folder size > (bytes, partially counted due to time limit). POSIX uses du -skx, Windows walks directly"""
    if not path.exists():
        return None, False
    if not shell.IS_WINDOWS and shell.has_command("du"):
        code, out, _ = shell.run(["du", "-skx", str(path)], timeout_seconds=max_seconds)
        if out.strip():
            try:
                return int(out.split()[0]) * 1024, code == 124
            except ValueError:
                pass  # odd du output > fall back to walking
    return _walk_bytes(path, max_seconds)


def _walk_bytes(path: Path, max_seconds: int) -> tuple[int, bool]:
    # Same volume only, links not followed
    deadline = time.monotonic() + max_seconds
    root_device = path.stat().st_dev
    total = 0
    pending = [str(path)]
    while pending:
        if time.monotonic() > deadline:
            return total, True
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if entry.is_dir(follow_symlinks=False):
                            # Windows DirEntry.stat() reports st_dev as zero.
                            device = (
                                os.stat(entry.path, follow_symlinks=False).st_dev
                                if shell.IS_WINDOWS
                                else info.st_dev
                            )
                            if device == root_device:
                                pending.append(entry.path)
                        else:
                            total += info.st_size
                    except OSError:
                        continue  # no permission or file gone
        except OSError:
            continue  # unreadable folders are not counted
    return total, False


def freeable_bytes(path: Path, max_seconds: int = FOLDER_MEASURE_SECONDS) -> tuple[int, bool]:
    """What deleting the folder gives back > (bytes, partially counted). Blocks shared with files outside it are left out:
    APFS clones (macOS) and hard links whose other names are elsewhere. Linux reflinks cannot be told apart
    """
    deadline = time.monotonic() + max_seconds
    total = 0
    links: dict[tuple, list] = {}
    pending = [str(path)]
    while pending:
        if time.monotonic() > deadline:
            return total, True
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if not (shell.IS_WINDOWS and is_other_volume(Path(entry.path))):
                                pending.append(entry.path)
                            continue
                        info = os.lstat(entry.path)
                    except OSError:
                        continue  # no permission or file gone
                    size = _private_size(entry.path, info)
                    if info.st_nlink > 1:
                        # [names not seen yet, bytes]: counted once every name turned out to be inside
                        seen = links.setdefault((info.st_dev, info.st_ino), [info.st_nlink, size])
                        seen[0] -= 1
                    else:
                        total += size
        except OSError:
            continue  # unreadable folders are not counted
    return total + sum(size for left, size in links.values() if left <= 0), False


def _private_size(path: str, info: os.stat_result) -> int:
    allocated = getattr(info, "st_blocks", None)
    allocated = info.st_size if allocated is None else allocated * 512
    if sys.platform != "darwin":
        return allocated
    private = _apfs_private_size(path)
    return allocated if private is None else min(private, allocated)


class _AttributeList(ctypes.Structure):
    _fields_ = [("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16), ("common", ctypes.c_uint32),
                ("volume", ctypes.c_uint32), ("directory", ctypes.c_uint32), ("file", ctypes.c_uint32),
                ("fork", ctypes.c_uint32)]


# <sys/attr.h>: five attribute groups, ATTR_CMNEXT_PRIVATESIZE, FSOPT_NOFOLLOW | FSOPT_ATTR_CMN_EXTENDED
_PRIVATE_SIZE_REQUEST = _AttributeList(5, 0, 0, 0, 0, 0, 0x8)
_PRIVATE_SIZE_OPTIONS = 0x1 | 0x20


def _apfs_private_size(path: str) -> int | None:
    """Bytes of this file no other file shares (getattrlist); None when the volume cannot say"""
    answer = ctypes.create_string_buffer(32)
    failed = ctypes.CDLL(None).getattrlist(os.fsencode(path), ctypes.byref(_PRIVATE_SIZE_REQUEST), answer,
                                           len(answer), _PRIVATE_SIZE_OPTIONS)
    # Answer: 4 bytes of length, then the 8 byte size
    return None if failed else int.from_bytes(answer.raw[4:12], sys.byteorder)


def newest_touch_seconds(path: Path, should_include_access: bool = True) -> float | None:
    """Most recent modification (or access) time of the folder and its direct children (epoch seconds). Call before sizing"""
    def touch_of(info) -> float:
        return max(info.st_mtime, info.st_atime) if should_include_access else info.st_mtime
    try:
        newest = touch_of(path.stat())
    except OSError:
        return None
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    newest = max(newest, touch_of(entry.stat(follow_symlinks=False)))
                except OSError:
                    continue  # entry gone
    except OSError:
        pass  # list unreadable > folder's own time only
    return newest


def age_days(epoch_seconds: float | None) -> float | None:
    return None if epoch_seconds is None else round((time.time() - epoch_seconds) / 86400, 1)
