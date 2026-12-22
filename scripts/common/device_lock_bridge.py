"""One device, one holder at a time: name rule and cross-reading of the two records (pro-orchestra lock <-> pro-launch lease)
Orchestra lock `device:<serial>` (work/orchestra/locks.json) · pro-launch lease (work/launch/_machine/device-claims.json)
Each side refuses what the other holds, so one answer comes back wherever the device is asked for. Standard library only (paths come from the caller)
Check and write of both sides run inside one machine-wide lock (exclusive), so two holders can never get in together
Copies: scripts/sync_extras.py generates the pro-orchestra copy; edit only scripts/common/device_lock_bridge.py
"""
from __future__ import annotations

import contextlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

# Lock name of a device: device:<serial or AVD name or UDID, lowercase>
DEVICE_LOCK_PREFIX = "device:"
# A device key shorter than this is not matched inside a longer lock name (galaxy-r39m207pj0t holds device r39m207pj0t)
MIN_KEY_CHARS_FOR_SUFFIX_MATCH = 6
# Characters that may stand between a prefix and the device key in a longer lock name: galaxy-<key> · phone:<key> · lab/<key>
NAME_KEY_SEPARATORS = "-:/"
# pro-launch lease ledger and the shared check-and-write lock: {work/launch}/_machine/ (common.state.MACHINE_BUCKET is the folder name)
LAUNCH_LEDGER_PARTS = ("_machine", "device-claims.json")
BRIDGE_LOCK_PARTS = ("_machine", "device-bridge.lock")
# A pro-launch lease counts as live this long after its last use when the lease does not carry its own limit (pro-launch default, 30 min)
LAUNCH_LEASE_IDLE_SECONDS = 30 * 60
# Backend whose lease outlives the idle limit while its owner process lives (a borrowed iPhone)
LAUNCH_PHONE_BACKEND = "physical_ios"
# Orchestra run folder: {work/orchestra}/{project}/runs/{run id}/run.json, "closed_at" set once the run ended (store.py owns the layout)
ORCHESTRA_RUNS_FOLDER = "runs"
ORCHESTRA_RUN_FILE = "run.json"
ORCHESTRA_CLOSED_AT_KEY = "closed_at"
# Shared lock: how long to wait for it (s) · age after which a lock file is a crashed holder's leftover (s) · retry interval (s)
BRIDGE_LOCK_WAIT_SECONDS = 10.0
BRIDGE_LOCK_STALE_SECONDS = 60.0
BRIDGE_LOCK_RETRY_SECONDS = 0.05


class BridgeLockBusy(RuntimeError):
    """The shared lock could not be taken in time: refuse (fail closed), never go on without it"""


def normalise_lock_name(name: str) -> str:
    """Lock names are lowercase: galaxy-R39M207PJ0T and galaxy-r39m207pj0t are one lock"""
    return (name or "").strip().lower()


def device_lock_name(device_key: str) -> str:
    return DEVICE_LOCK_PREFIX + normalise_lock_name(device_key)


def caller_ids(env_names: Iterable[str], environ=None) -> list:
    """Every id the named environment variables give this session (empty when none is set: such a caller counts as another session)
    env_names: each side names its own (pro-launch session identity · pro-orchestra runtime registry)
    """
    environment = os.environ if environ is None else environ
    values = [str(environment.get(name) or "").strip() for name in env_names]
    return list(dict.fromkeys(value for value in values if value))


def lock_names_device(lock_name: str, device_key: str) -> bool:
    """device:<key> exactly, or a longer name that ends with <separator><key> (galaxy-<key>); never a key inside another key (pixel_8 vs pixel_8_pro)"""
    name, key = normalise_lock_name(lock_name), normalise_lock_name(device_key)
    if not key:
        return False
    if name == DEVICE_LOCK_PREFIX + key:
        return True
    return len(key) >= MIN_KEY_CHARS_FOR_SUFFIX_MATCH and any(name.endswith(separator + key) for separator in NAME_KEY_SEPARATORS)


def is_device_lock_name(lock_name: str) -> bool:
    return normalise_lock_name(lock_name).startswith(DEVICE_LOCK_PREFIX)


@contextlib.contextmanager
def exclusive(lock_path: Path) -> Iterator[None]:
    """Machine-wide lock around "check the other record, then write mine" (both sides use the same file)
    A lock file older than BRIDGE_LOCK_STALE_SECONDS is a crashed holder's leftover and is taken over. BridgeLockBusy when it cannot be taken
    """
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + BRIDGE_LOCK_WAIT_SECONDS
    while True:
        try:
            handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            _remove_if_stale(path)
        except OSError as error:
            raise BridgeLockBusy(f"cannot create {path}: {error}") from error
        if time.monotonic() >= deadline:
            raise BridgeLockBusy(f"{path} is held by another process")
        time.sleep(BRIDGE_LOCK_RETRY_SECONDS)
    try:
        os.write(handle, str(os.getpid()).encode("ascii"))
        yield
    finally:
        os.close(handle)
        with contextlib.suppress(OSError):
            path.unlink()


def blocking_orchestra_lock(locks_path: Path, device_keys: Iterable[str], ids: Iterable[str]) -> Optional[dict]:
    """pro-launch side: the orchestra lock that holds this device for someone else (live lock only) > its record, else None
    own: the record's agent id or recorded session ids share a value with the caller's ids; a caller without any id is never the holder
    """
    caller = set(ids)
    keys = [key for key in device_keys if key]
    for name, record in _read_json(locks_path).get("locks", {}).items():
        if not any(lock_names_device(name, key) for key in keys) or _has_passed(record.get("lease_until")):
            continue
        # A lock of a closed or removed run is free (computer_locks drops it on read, too)
        if not _is_orchestra_run_open(Path(locks_path).parent, record.get("project"), record.get("run_id")):
            continue
        holder_ids = {record.get("agent_id"), *(record.get("session_ids") or [])}
        if caller & holder_ids:
            continue
        return {"name": name, "holder_run": record.get("run_name") or record.get("run_id"),
                "holder_agent": record.get("agent_id"), "holder_runtime": record.get("runtime"),
                "since": record.get("since"), "lease_until": record.get("lease_until"), "is_caller_unidentified": not caller}
    return None


def renew_orchestra_lock(locks_path: Path, device_keys: Iterable[str], ids: Iterable[str]) -> None:
    """pro-launch side: the caller drives a device > its own orchestra lock on it (or a lock named simulator / emulator) is renewed"""
    caller, keys, path = set(ids), [key for key in device_keys if key], Path(locks_path)
    if not caller or not path.is_file():
        return
    with _ledger_file_lock(path):
        data = _read_json(path)
        is_changed = False
        for name, record in data.get("locks", {}).items():
            if not caller & {record.get("agent_id"), *(record.get("session_ids") or [])}:
                continue
            if not (name in ("simulator", "emulator") or any(lock_names_device(name, key) for key in keys)):
                continue
            minutes = record.get("minutes") or LAUNCH_LEASE_IDLE_SECONDS / 60
            end = datetime.fromtimestamp(time.time() + minutes * 60, timezone.utc).isoformat(timespec="seconds")
            if end > str(record.get("lease_until")):
                record["lease_until"] = end
                is_changed = True
        if is_changed:
            temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, path)


def blocking_launch_lease(ledger_path: Path, lock_name: str, ids: Iterable[str],
                          is_process_alive: Callable[[int], bool]) -> Optional[dict]:
    """orchestra side: the live pro-launch lease of another session on the device this lock name stands for > its summary, else None
    The device is known by its ledger key (AVD name · UDID · serial) and by each lease's running id (emulator-5554)
    is_process_alive: the caller's OS-safe liveness check (common.proc.pid_alive)
    """
    caller = set(ids)
    now = time.time()
    for key, entry in _read_json(ledger_path).get("devices", {}).items():
        for lease in entry.get("leases") or []:
            names = (key, lease.get("instance"))
            if not any(name and lock_names_device(lock_name, name) for name in names):
                continue
            if lease.get("session") in caller or not _is_launch_lease_live(lease, now, is_process_alive):
                continue
            idle_end = float(lease.get("last_used") or lease.get("acquired_at") or now) + _idle_limit_seconds(lease)
            return {"name": normalise_lock_name(lock_name), "device": lease.get("instance") or key,
                    "holder_session": lease.get("session"), "project_root": lease.get("project_root") or "-",
                    "purpose": lease.get("purpose"),
                    "lease_until": datetime.fromtimestamp(idle_end, timezone.utc).isoformat(timespec="seconds")}
    return None


def live_launch_leases(ledger_path: Path, is_process_alive: Callable[[int], bool]) -> list:
    """Every live pro-launch lease > [{device, session, purpose, last_used}]"""
    now = time.time()
    found = []
    for key, entry in _read_json(ledger_path).get("devices", {}).items():
        for lease in entry.get("leases") or []:
            if _is_launch_lease_live(lease, now, is_process_alive):
                last_used = float(lease.get("last_used") or lease.get("acquired_at") or now)
                found.append({"device": key, "instance": lease.get("instance") or key, "session": lease.get("session"),
                              "purpose": lease.get("purpose"),
                              "last_used": datetime.fromtimestamp(last_used, timezone.utc).isoformat(timespec="seconds")})
    return found


def drop_launch_leases(ledger_path: Path, lock_name: str, ids: Iterable[str]) -> dict:
    """Give back this session's pro-launch leases on the device a lock name stands for > {"released": [...], "kept": [...]}
    A lease whose session changed device settings is kept: only pro-launch's release puts them back
    """
    caller = set(ids)
    outcome = {"released": [], "kept": []}
    path = Path(ledger_path)
    if not caller or not path.is_file():
        return outcome
    with _ledger_file_lock(path):
        data = _read_json(path)
        for key, entry in data.get("devices", {}).items():
            changed = {setting.get("session") for setting in entry.get("settings") or []}
            for lease in list(entry.get("leases") or []):
                if lease.get("session") not in caller or not any(
                        name and lock_names_device(lock_name, name) for name in (key, lease.get("instance"))):
                    continue
                device = lease.get("instance") or key
                if lease.get("session") in changed:
                    outcome["kept"].append(device)
                    continue
                entry["leases"].remove(lease)
                outcome["released"].append(device)
        if outcome["released"]:
            temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, path)
    return outcome


@contextlib.contextmanager
def _ledger_file_lock(ledger_path: Path) -> Iterator[None]:
    """pro-launch's own ledger lock (<ledger>.lock: flock, msvcrt on Windows); BridgeLockBusy when it stays held"""
    with open(ledger_path.with_name(f"{ledger_path.name}.lock"), "a+b") as handle:
        deadline = time.monotonic() + BRIDGE_LOCK_WAIT_SECONDS
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise BridgeLockBusy(f"{ledger_path} is locked by another process") from error
                time.sleep(BRIDGE_LOCK_RETRY_SECONDS)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _idle_limit_seconds(lease: dict) -> float:
    """The limit the lease was written with (launch.devices.lease_idle_minutes at that time), else the pro-launch default"""
    limit = lease.get("idle_limit_seconds")
    return float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) and limit > 0 else LAUNCH_LEASE_IDLE_SECONDS


def _is_orchestra_run_open(orchestra_folder: Path, project, run_id) -> bool:
    if not isinstance(project, str) or not isinstance(run_id, str) or not project or not run_id:
        return False
    run_file = orchestra_folder / project / ORCHESTRA_RUNS_FOLDER / run_id / ORCHESTRA_RUN_FILE
    if not run_file.is_file():
        return False
    return not _read_json(run_file).get(ORCHESTRA_CLOSED_AT_KEY)


def _is_launch_lease_live(lease: dict, now: float, is_process_alive: Callable[[int], bool]) -> bool:
    """False when the owner process is gone, else true while the last use is within the lease's idle limit"""
    pid = (lease.get("host") or {}).get("pid")
    is_alive = is_process_alive(pid) if isinstance(pid, int) and pid > 0 else None
    if is_alive is False:
        return False
    if is_alive and lease.get("backend") == LAUNCH_PHONE_BACKEND:
        return True
    last_used = lease.get("last_used") or lease.get("acquired_at") or 0
    return (now - float(last_used)) < _idle_limit_seconds(lease)


def _remove_if_stale(path: Path) -> None:
    try:
        if time.time() - path.stat().st_mtime > BRIDGE_LOCK_STALE_SECONDS:
            path.unlink()
    except OSError:
        pass   # gone already, or taken over by another waiter


def _has_passed(timestamp_text) -> bool:
    """The ISO 8601 time is now or earlier; anything unreadable has not passed"""
    try:
        moment = datetime.fromisoformat(str(timestamp_text))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= moment


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
