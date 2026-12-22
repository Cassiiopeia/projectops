"""Device held by a pro-orchestra lock (`lock take device:<serial>`): read-only view of the orchestra record, shared with `lock take` (device_lock_bridge)
A live lock of another session > refusal in the gate · skipped in the device pool. Whether the caller is the holder: agent id or session ids of the lock
A caller with no session id is never the holder (set LAUNCH_SESSION=<agent id> to be recognised)
"""
from __future__ import annotations

import contextlib
from typing import Iterator

from common import device_lock_bridge
from common.projectops_paths import work_dir

from pro_launch.runtime import device_ledger
from pro_launch.runtime.session_identity import session_ids

# Orchestra lock record: {work/orchestra}/locks.json (pro-orchestra computer_locks.py owns it)
ORCHESTRA_FOLDER_NAME = "orchestra"
LOCKS_FILE_NAME = "locks.json"
# Name-only device selectors cannot tell which device they mean
UNNAMED_DEVICE_IDS = ("booted",)


def locks_path():
    return work_dir(ORCHESTRA_FOLDER_NAME) / LOCKS_FILE_NAME


@contextlib.contextmanager
def bridge_lock() -> Iterator[None]:
    """Shared lock (with `lock take`) around "check the orchestra lock, then write the lease" > LedgerBusyError when it cannot be taken (fail closed)"""
    try:
        with device_lock_bridge.exclusive(device_ledger.ledger_path().with_name(device_lock_bridge.BRIDGE_LOCK_PARTS[-1])):
            yield
    except device_lock_bridge.BridgeLockBusy as error:
        raise device_ledger.LedgerBusyError(str(error)) from error


def renew_own_lock(*device_keys: str | None) -> None:
    """This session drives the device: its own lock lease moves on. Never stops the device command when it cannot"""
    keys = [key for key in device_keys if key and key not in UNNAMED_DEVICE_IDS]
    with contextlib.suppress(OSError, device_lock_bridge.BridgeLockBusy):
        device_lock_bridge.renew_orchestra_lock(locks_path(), keys, session_ids())


def check_device_lock(*device_keys: str | None) -> dict | None:
    """Warning dict (code device_busy) when another session's live orchestra lock holds the device, else None.

    is_caller_unidentified: the caller has no session id variable, so it is told apart from the holder by nothing.
    """
    keys = [key for key in device_keys if key and key not in UNNAMED_DEVICE_IDS]
    if not keys:
        return None
    lock = device_lock_bridge.blocking_orchestra_lock(locks_path(), keys, session_ids())
    if lock is None:
        return None
    holder = f"{lock['holder_agent']} ({lock['holder_runtime'] or 'unknown runtime'}, run {lock['holder_run']})"
    unidentified_hint = (f" This shell has no session id variable: if the lock is yours, export LAUNCH_SESSION={lock['holder_agent']} first."
                         if lock["is_caller_unidentified"] else "")
    return {"code": "device_busy", "device": keys[0], **lock,
            "message": f"device is held by orchestra lock {lock['name']} of {holder} since {lock['since']}, until {lock['lease_until']}",
            "next": "wait and ask again after that time, use another device, or ask the holder to release the lock "
                    f"(orchestra lock release {lock['name']}); never use the device meanwhile.{unidentified_hint}"}


def as_pool_lease(lock: dict) -> dict:
    """The lock as a live lease of another session, so device acquire waits for it or picks another device"""
    return {"lease_id": f"orchestra-{lock['name']}", "session": lock["holder_agent"], "host": None, "backend": None,
            "project_root": None, "purpose": f"orchestra lock {lock['name']} until {lock['lease_until']}",
            "acquired_at": None, "last_used": None, "is_expired": False}
