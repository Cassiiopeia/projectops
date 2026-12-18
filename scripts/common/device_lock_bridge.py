"""One device, one holder at a time: name rule and cross-reading of the two records (pro-orchestra lock <-> pro-launch lease)
Orchestra lock `device:<serial>` (work/orchestra/locks.json) · pro-launch lease (work/launch/_machine/device-claims.json)
Each side refuses what the other holds, so one answer comes back wherever the device is asked for. Standard library only (paths come from the caller)
Copies: scripts/sync_extras.py generates the pro-orchestra copy; edit only scripts/common/device_lock_bridge.py
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

# Lock name of a device: device:<serial or AVD name or UDID, lowercase>
DEVICE_LOCK_PREFIX = "device:"
# A device key shorter than this is not looked for inside other lock names (galaxy-r39m207pj0t holds device r39m207pj0t)
MIN_KEY_CHARS_FOR_NAME_CONTAINS = 6
# pro-launch lease ledger: {work/launch}/_machine/device-claims.json (common.state.MACHINE_BUCKET is the folder name)
LAUNCH_LEDGER_PARTS = ("_machine", "device-claims.json")
# A pro-launch lease counts as live this long after its last use (30 min, the pro-launch default)
LAUNCH_LEASE_IDLE_SECONDS = 30 * 60
# Backend whose lease outlives the idle limit while its owner process lives (a borrowed iPhone)
LAUNCH_PHONE_BACKEND = "physical_ios"
# Orchestra run folder: {work/orchestra}/{project}/runs/{run id}/run.json, "closed_at" set once the run ended (store.py owns the layout)
ORCHESTRA_RUNS_FOLDER = "runs"
ORCHESTRA_RUN_FILE = "run.json"
ORCHESTRA_CLOSED_AT_KEY = "closed_at"


def normalise_lock_name(name: str) -> str:
    """Lock names are lowercase: galaxy-R39M207PJ0T and galaxy-r39m207pj0t are one lock"""
    return (name or "").strip().lower()


def device_lock_name(device_key: str) -> str:
    return DEVICE_LOCK_PREFIX + normalise_lock_name(device_key)


def caller_ids(env_names: Iterable[str], environ=None) -> list:
    """Every id the named environment variables give this session (empty when none is set > the caller cannot be told from others)
    env_names: each side names its own (pro-launch session identity · pro-orchestra runtime registry)
    """
    environment = os.environ if environ is None else environ
    values = [str(environment.get(name) or "").strip() for name in env_names]
    return list(dict.fromkeys(value for value in values if value))


def lock_names_device(lock_name: str, device_key: str) -> bool:
    """device:<key> exactly, or a longer lock name that contains the key (key of at least MIN_KEY_CHARS_FOR_NAME_CONTAINS)"""
    name, key = normalise_lock_name(lock_name), normalise_lock_name(device_key)
    if not key:
        return False
    return name == DEVICE_LOCK_PREFIX + key or (len(key) >= MIN_KEY_CHARS_FOR_NAME_CONTAINS and key in name)


def is_device_lock_name(lock_name: str) -> bool:
    return normalise_lock_name(lock_name).startswith(DEVICE_LOCK_PREFIX)


def blocking_orchestra_lock(locks_path: Path, device_keys: Iterable[str], ids: Iterable[str]) -> Optional[dict]:
    """pro-launch side: the orchestra lock that holds this device for someone else (live lease only) > its record, else None
    own: the record's agent id or recorded session ids share a value with the caller's ids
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
                "since": record.get("since"), "lease_until": record.get("lease_until"),
                "is_caller_unknown": not caller}
    return None


def blocking_launch_lease(ledger_path: Path, lock_name: str, ids: Iterable[str],
                          is_process_alive: Callable[[int], bool]) -> Optional[dict]:
    """orchestra side: the live pro-launch lease of another session on the device this lock name stands for > its summary, else None
    is_process_alive: the caller's OS-safe liveness check (common.proc.pid_alive)
    """
    caller = set(ids)
    now = time.time()
    for key, entry in _read_json(ledger_path).get("devices", {}).items():
        if not lock_names_device(lock_name, key):
            continue
        for lease in entry.get("leases") or []:
            if lease.get("session") in caller or not _is_launch_lease_live(lease, now, is_process_alive):
                continue
            idle_end = float(lease.get("last_used") or lease.get("acquired_at") or now) + LAUNCH_LEASE_IDLE_SECONDS
            return {"name": normalise_lock_name(lock_name), "device": lease.get("instance") or key,
                    "holder_session": lease.get("session"), "project_root": lease.get("project_root") or "-",
                    "purpose": lease.get("purpose"),
                    "lease_until": datetime.fromtimestamp(idle_end, timezone.utc).isoformat(timespec="seconds")}
    return None


def _is_orchestra_run_open(orchestra_folder: Path, project, run_id) -> bool:
    if not isinstance(project, str) or not isinstance(run_id, str) or not project or not run_id:
        return False
    run_file = orchestra_folder / project / ORCHESTRA_RUNS_FOLDER / run_id / ORCHESTRA_RUN_FILE
    if not run_file.is_file():
        return False
    return not _read_json(run_file).get(ORCHESTRA_CLOSED_AT_KEY)


def _is_launch_lease_live(lease: dict, now: float, is_process_alive: Callable[[int], bool]) -> bool:
    """False when the owner process is gone, else true while the last use is within the idle limit"""
    pid = (lease.get("host") or {}).get("pid")
    is_alive = is_process_alive(pid) if isinstance(pid, int) and pid > 0 else None
    if is_alive is False:
        return False
    if is_alive and lease.get("backend") == LAUNCH_PHONE_BACKEND:
        return True
    last_used = lease.get("last_used") or lease.get("acquired_at") or 0
    return (now - float(last_used)) < LAUNCH_LEASE_IDLE_SECONDS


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
