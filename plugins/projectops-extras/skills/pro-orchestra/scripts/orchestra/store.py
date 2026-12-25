"""Run state on disk: project and run folders, current-run pointer, file lock, atomic JSON write
Layout: work/orchestra/<project>/{current.json, runs/<run-id>/{run,ledger,roster}.json}
Lock order when one change holds several: messages state > ledger > roster or decisions (never the other way round)
"""
from __future__ import annotations

import contextlib
import copy
import errno
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, Optional

from .projectops_paths import work_dir

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

# Folder name under work/ (run state must survive across sessions)
SKILL_FOLDER_NAME = "orchestra"
RUNS_FOLDER_NAME = "runs"
# Pointer to the active run (a file, not a symlink: symlinks need rights on Windows)
CURRENT_FILE_NAME = "current.json"
RUN_FILE_NAME = "run.json"
# run.json key close sets: the time the run ended
CLOSED_AT_KEY = "closed_at"
# run.json key init sets: the repo folder the run was started in (a --run from another folder finds its project there)
ROOT_KEY = "root"
LEDGER_FILE_NAME = "ledger.json"
ROSTER_FILE_NAME = "roster.json"
LOCK_FILE_SUFFIX = ".lock"
# State files of a run that keep a copy beside them (<name>.bak): restore puts it back when the file is damaged
MIRRORED_FILE_NAMES = (RUN_FILE_NAME, LEDGER_FILE_NAME, ROSTER_FILE_NAME, "notes.json", "inbox.json", "decisions.json",
                       "messages.json")
COPY_FILE_SUFFIX = ".bak"
# Seconds to wait for a lock another session holds, polled the same way on every OS, then give up
LOCK_TIMEOUT_SECONDS = 30
LOCK_POLL_SECONDS = 0.02
# flock reports a held lock as one of these (varies by OS)
LOCK_HELD_ERRNOS = (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK)
# Windows refuses os.replace while a reader has the target open: retry this many times, this long apart, then give up
REPLACE_ATTEMPTS = 10
REPLACE_RETRY_SECONDS = 0.05
# One folder name: not empty, no leading dot (blocks "." and ".."), no separators or characters Windows refuses
PLAIN_FOLDER_NAME_PATTERN = re.compile(r'^[^.\\/:*?"<>|\x00-\x1f][^\\/:*?"<>|\x00-\x1f]*$')
# Run id: <UTC yyyymmdd-hhmmss>-<4 random hex> (the suffix separates two inits in the same second)
RUN_ID_RANDOM_HEX_LENGTH = 4


class StoreError(Exception):
    """A state file exists but cannot be used (not UTF-8, not JSON, not an object): never overwritten silently"""


class LockTimeoutError(Exception):
    """Another session held the lock for the whole timeout"""


# Folders

def project_dir(key: str) -> Path:
    """work/orchestra/<project>. Not created here"""
    return work_dir(SKILL_FOLDER_NAME, should_migrate=False) / _checked_name(key, "project key")


def run_dir(key: str, run_id: str) -> Path:
    """work/orchestra/<project>/runs/<run-id>. Not created here"""
    return project_dir(key) / RUNS_FOLDER_NAME / _checked_name(run_id, "run id")


def project_key_of(run: Path) -> str:
    """Project key of a run folder (the folder run_dir returns)"""
    return Path(run).parent.parent.name


def _checked_name(name: str, what: str) -> str:
    if not _is_plain_folder_name(name):
        raise ValueError(f"{what} is not a plain folder name: {name!r}")
    return name


def _is_plain_folder_name(name: object) -> bool:
    return isinstance(name, str) and bool(PLAIN_FOLDER_NAME_PATTERN.match(name))


# Current run

def current_run_id(key: str) -> Optional[str]:
    """Run id the pointer names, or None when there is no pointer or its run folder is gone"""
    pointer = read_json(project_dir(key) / CURRENT_FILE_NAME, {})
    run_id = pointer.get("run_id")
    if not _is_plain_folder_name(run_id):
        return None
    return run_id if (project_dir(key) / RUNS_FOLDER_NAME / run_id).is_dir() else None


def set_current(key: str, run_id: str) -> None:
    write_json(project_dir(key) / CURRENT_FILE_NAME, {"run_id": _checked_name(run_id, "run id")})


def clear_current(key: str, run_id: str) -> bool:
    """Remove the pointer when it names run_id; True when it was removed
    The file goes (not an empty pointer): the lineage hook treats a project with a current.json as having a run
    A PermissionError (a reader holds the file open on Windows) is retried like os.replace; the last one is raised
    """
    pointer_path = project_dir(key) / CURRENT_FILE_NAME
    try:
        if read_json(pointer_path, {}).get("run_id") != run_id:
            return False
        _retry_on_permission_error(pointer_path.unlink)
    except (FileNotFoundError, StoreError):
        return False
    return True


def project_keys_with_run(run_id: str) -> list:
    """Project keys under work/orchestra that hold runs/<run_id> (run ids are unique, so at most one is expected)"""
    if not _is_plain_folder_name(run_id):
        return []
    try:
        with os.scandir(work_dir(SKILL_FOLDER_NAME, should_migrate=False)) as entries:
            return sorted(entry.name for entry in entries
                          if _is_plain_folder_name(entry.name) and Path(entry.path, RUNS_FOLDER_NAME, run_id).is_dir())
    except OSError:
        return []


def project_keys_with_current_run() -> list:
    """Project keys under work/orchestra that have a current.json"""
    try:
        with os.scandir(work_dir(SKILL_FOLDER_NAME, should_migrate=False)) as entries:
            return sorted(entry.name for entry in entries
                          if _is_plain_folder_name(entry.name) and Path(entry.path, CURRENT_FILE_NAME).is_file())
    except OSError:
        return []


def root_of(run: Path) -> Optional[Path]:
    """Repo folder run.json records, when it still exists (runs made before it was recorded have none)"""
    try:
        root_text = read_json(Path(run) / RUN_FILE_NAME, {}).get(ROOT_KEY)
    except StoreError:
        return None
    return Path(root_text) if isinstance(root_text, str) and root_text and Path(root_text).is_dir() else None


def closed_at_of(run: Path) -> Optional[str]:
    """Time run.json records for a closed run, None for an open one (an unreadable run.json counts as open)"""
    try:
        closed_at = read_json(Path(run) / RUN_FILE_NAME, {}).get(CLOSED_AT_KEY)
    except StoreError:
        return None
    return closed_at if isinstance(closed_at, str) and closed_at else None


# New run

def new_ledger() -> dict:
    return {"tasks": []}


def new_roster() -> dict:
    return {"roles": {}, "agents": {}}


def create_run(key: str, goal: Optional[str], root: Optional[Path] = None, name: Optional[str] = None) -> str:
    """New run folder with run.json (with the repo root when given), ledger.json and roster.json; returns the run id
    current is not moved here
    """
    runs_folder = project_dir(key) / RUNS_FOLDER_NAME
    runs_folder.mkdir(parents=True, exist_ok=True)
    run_id = _claim_new_run_folder(runs_folder)
    run = runs_folder / run_id
    write_json(run / RUN_FILE_NAME, {"run_id": run_id, "project": key, "goal": goal,
                                     ROOT_KEY: str(root) if root is not None else None, "name": name, "open": True, "proof_seen": True,
                                     "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    write_json(run / LEDGER_FILE_NAME, new_ledger())
    write_json(run / ROSTER_FILE_NAME, new_roster())
    return run_id


def _claim_new_run_folder(runs_folder: Path) -> str:
    """mkdir is the claim: a taken id (same second, same random suffix) is simply drawn again"""
    while True:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_id = f"{stamp}-{uuid.uuid4().hex[:RUN_ID_RANDOM_HEX_LENGTH]}"
        try:
            (runs_folder / run_id).mkdir()
        except FileExistsError:
            continue
        return run_id


# JSON files

def read_json(path: Path, default: dict) -> dict:
    """Parsed object, or a copy of default when the file does not exist. Unusable content raises StoreError
    A BOM at the start is accepted (editors on Windows add it); writes never add one
    """
    try:
        # Windows refuses to open a file while a writer replaces it
        text = _retry_on_permission_error(lambda: Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return copy.deepcopy(default)
    except UnicodeDecodeError as error:
        raise StoreError(f"{path} is not UTF-8 text: {error}") from error
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise StoreError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise StoreError(f"{path} does not hold a JSON object")
    return parsed


def write_json(path: Path, data: dict, file_mode: Optional[int] = None) -> None:
    """The object as indented UTF-8 JSON, written the way write_text writes"""
    path = Path(path)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_text(path, text, file_mode)
    if path.name in MIRRORED_FILE_NAMES and path.parent.parent.name == RUNS_FOLDER_NAME:
        # Best effort: the state itself is saved already
        with contextlib.suppress(OSError):
            write_text(copy_path_of(path), text, file_mode)


def copy_path_of(path: Path) -> Path:
    return path.with_name(path.name + COPY_FILE_SUFFIX)


def write_text(path: Path, text: str, file_mode: Optional[int] = None) -> None:
    """Temp file in the same folder > flush to disk > os.replace; a crash leaves the old file whole (temp removed on failure)
    file_mode (e.g. 0o600) is set on the temp file before the replace, so the final file is never readable wider than that
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    # Created with file_mode from the start: the temp file never exists with a wider mode than the final file
    opener = None if file_mode is None else (lambda name, flags: os.open(name, flags, file_mode))
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n", opener=opener) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if file_mode is not None:
            os.chmod(temporary, file_mode)
        _replace_with_retry(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def read_json_locked(path: Path, default: dict, timeout_seconds: Optional[float] = None) -> dict:
    """read_json under the file's own lock, so a writer never replaces the file while it is read (Windows refuses that)"""
    with locked(path, timeout_seconds):
        return read_json(path, default)


def _replace_with_retry(temporary: Path, path: Path) -> None:
    """os.replace, tried again briefly on PermissionError (a reader holds the target open on Windows)"""
    _retry_on_permission_error(lambda: os.replace(temporary, path))


def _retry_on_permission_error(action: Callable[[], object]) -> object:
    """action(), tried again REPLACE_ATTEMPTS times in all, REPLACE_RETRY_SECONDS apart, while it raises PermissionError"""
    for attempt_number in range(1, REPLACE_ATTEMPTS + 1):
        try:
            return action()
        except PermissionError:
            if attempt_number == REPLACE_ATTEMPTS:
                raise
            time.sleep(REPLACE_RETRY_SECONDS)


# Lock

@contextlib.contextmanager
def locked(path: Path, timeout_seconds: Optional[float] = None) -> Iterator[None]:
    """Exclusive lock on <path>.lock across processes and threads (flock on POSIX, msvcrt on Windows)
    Polls without blocking until timeout_seconds (default LOCK_TIMEOUT_SECONDS), then raises LockTimeoutError
    Not re-entrant: taking the same path twice in one thread times out. The lock file stays on disk
    """
    path = Path(path)
    lock_path = path.with_name(path.name + LOCK_FILE_SUFFIX)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+b") as lock_file:
        _acquire(lock_file, LOCK_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds)
        try:
            yield
        finally:
            _release(lock_file)


def _acquire(lock_file, timeout_seconds: float) -> None:
    if sys.platform == "win32":
        # msvcrt locks a byte range: byte 0 must exist
        lock_file.seek(0, os.SEEK_END)
        if lock_file.tell() == 0:
            lock_file.write(b"\0")
            lock_file.flush()
    deadline = time.monotonic() + timeout_seconds
    while not _try_acquire(lock_file):
        if time.monotonic() >= deadline:
            raise LockTimeoutError(f"could not lock {lock_file.name} within {timeout_seconds:g} seconds")
        time.sleep(LOCK_POLL_SECONDS)


def _try_acquire(lock_file) -> bool:
    """One non-blocking attempt: True when the lock is now ours, False when another holder has it"""
    if sys.platform == "win32":
        lock_file.seek(0)
        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in LOCK_HELD_ERRNOS:
            return False
        raise
    return True


def _release(lock_file) -> None:
    if sys.platform != "win32":
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        return
    lock_file.seek(0)
    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
