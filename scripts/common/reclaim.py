"""Clean-up rules shared by `launch clean` and `orchestra gc`: measure, list, then remove only what the list holds.

Original: scripts/common/reclaim.py (copied into extras by scripts/sync_extras.py).
An owning command decides what is offered right now. Removal takes a list file made by its dry run and removes a path
only when it is in the list, still offered, unchanged in size and time, and reached without a link.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path

LIST_MAX_AGE_SECONDS = 60 * 60
BYTES_PER_MEGABYTE = 1024 * 1024
LOG_FILE_NAME = "reclaim.jsonl"


def measure(path: Path) -> tuple[int, float]:
    """(disk bytes, newest modification time) of a file or folder; links are not followed, files only stat-ed"""
    total, newest = 0, 0.0
    pending = [str(path)]
    while pending:
        current = pending.pop()
        try:
            status = os.lstat(current)
            if os.path.isdir(current) and not os.path.islink(current):
                pending.extend(os.path.join(current, name) for name in os.listdir(current))
        except OSError:
            continue
        total += getattr(status, "st_blocks", 0) * 512 or status.st_size
        newest = max(newest, status.st_mtime)
    return total, newest


def is_plainly_inside(path: Path, root: Path) -> bool:
    """True when path lies below root and no folder between them (or the path itself) is a link"""
    relative = os.path.relpath(path, root)
    if relative == os.curdir or relative.split(os.sep)[0] == os.pardir or os.path.isabs(relative):
        return False
    return os.path.realpath(path) == os.path.join(os.path.realpath(root), relative)


def item(path: Path, root: Path, reason: str) -> dict:
    """One entry of a list: path relative to root, size, time and why"""
    byte_count, modified = measure(path)
    return {"path": Path(os.path.relpath(path, root)).as_posix(), "bytes": byte_count, "mtime": modified, "reason": reason}


def megabytes(byte_count: int) -> float:
    return round(byte_count / BYTES_PER_MEGABYTE, 1)


def by_reason(items: list[dict]) -> list[dict]:
    """Totals per reason, largest first"""
    totals: dict[str, list[int]] = {}
    for entry in items:
        total = totals.setdefault(entry["reason"], [0, 0])
        total[0] += 1
        total[1] += entry["bytes"]
    rows = [{"reason": reason, "count": count, "size_mb": megabytes(size)} for reason, (count, size) in totals.items()]
    return sorted(rows, key=lambda row: -row["size_mb"])


def write_list(folder: Path, scope: str, root: Path, offered: list[dict], listed_only: list[dict],
               skipped: list[dict]) -> Path:
    """The full dry-run result as a file; `offered` is what a removal may take"""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{scope}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json"
    content = {"scope": scope, "root": str(root), "created_at": time.time(), "offered": offered,
               "listed_only": listed_only, "skipped": skipped}
    target.write_text(json.dumps(content, indent=1), encoding="utf-8")
    return target


def read_list(list_path: Path, scope: str, root: Path) -> tuple[list[dict], str]:
    """(offered entries, "") or ([], why the file cannot be used)"""
    try:
        content = json.loads(Path(list_path).read_text(encoding="utf-8"))
        if content["scope"] != scope or content["root"] != str(root):
            return [], "list_of_something_else"
        age = time.time() - float(content["created_at"])
        entries = [entry for entry in content["offered"] if isinstance(entry["path"], str)]
    except (OSError, ValueError, KeyError, TypeError):
        return [], "list_unreadable"
    if not 0 <= age <= LIST_MAX_AGE_SECONDS:
        return [], "list_too_old"
    return entries, ""


def remove_listed(entries: list[dict], offered_now: list[dict], root: Path, log_folder: Path,
                  still_allowed=lambda path: True) -> tuple[list[dict], list[dict]]:
    """(removed, skipped with why). still_allowed is asked again right before each removal"""
    current = {entry["path"]: entry for entry in offered_now}
    removed, skipped = [], []
    log_folder.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        path = root / entry["path"]
        now = current.get(entry["path"])
        if not os.path.lexists(path):
            why = "gone"
        elif not is_plainly_inside(path, root):
            why = "linked_or_outside"
        elif now is None:
            why = "no_longer_offered"
        elif (now["bytes"], now["mtime"]) != (entry.get("bytes"), entry.get("mtime")):
            why = "changed"
        elif not still_allowed(path):
            why = "in_use"
        else:
            why = _remove(path)
        if why:
            skipped.append({"path": entry["path"], "why": why})
            continue
        removed.append(now)
        with open(log_folder / LOG_FILE_NAME, "a", encoding="utf-8") as log:
            log.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "root": str(root), **now}) + "\n")
    return removed, skipped


def remove_path(path: Path) -> None:
    """Delete a file or folder; on Windows a read-only file (git objects) is made writable and tried again"""
    def retry_writable(function, failed_path, error):
        if os.name != "nt":
            raise error if isinstance(error, BaseException) else error[1]
        os.chmod(failed_path, stat.S_IWRITE)
        function(failed_path)

    if path.is_dir():
        shutil.rmtree(path, **{"onexc" if sys.version_info >= (3, 12) else "onerror": retry_writable})
        return
    try:
        path.unlink()
    except PermissionError as error:
        retry_writable(os.unlink, path, error)


def _remove(path: Path) -> str:
    try:
        remove_path(path)
    except OSError as error:
        return f"error: {error}"
    return ""
