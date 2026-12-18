"""Device held by a pro-orchestra lock (`lock take device:<serial>`): read-only view of the orchestra record, shared with `lock take` (device_lock_bridge)
A live lock of another session > refusal in the gate · skipped in the device pool. Whether the caller is the holder: agent id or session ids of the lock
"""
from __future__ import annotations

from common import device_lock_bridge
from common.projectops_paths import work_dir

from pro_launch.runtime.session_identity import session_ids

# Orchestra lock record: {work/orchestra}/locks.json (pro-orchestra computer_locks.py owns it)
ORCHESTRA_FOLDER_NAME = "orchestra"
LOCKS_FILE_NAME = "locks.json"
# Name-only device selectors cannot tell which device they mean
UNNAMED_DEVICE_IDS = ("booted",)


def locks_path():
    return work_dir(ORCHESTRA_FOLDER_NAME) / LOCKS_FILE_NAME


def check_device_lock(*device_keys: str | None) -> dict | None:
    """Warning dict (code device_busy) when another session's live orchestra lock holds the device, else None.

    is_caller_unknown: no session id in the environment, so the caller may be the holder — the gate warns instead of refusing.
    """
    keys = [key for key in device_keys if key and key not in UNNAMED_DEVICE_IDS]
    if not keys:
        return None
    lock = device_lock_bridge.blocking_orchestra_lock(locks_path(), keys, session_ids())
    if lock is None:
        return None
    holder = f"{lock['holder_agent']} ({lock['holder_runtime'] or 'unknown runtime'}, run {lock['holder_run']})"
    return {"code": "device_busy", "device": keys[0], **lock,
            "message": f"device is held by orchestra lock {lock['name']} of {holder} since {lock['since']}, until {lock['lease_until']}",
            "next": "wait and ask again after that time, use another device, or ask the holder to release the lock "
                    f"(orchestra lock release {lock['name']}); never use the device meanwhile"}


def as_pool_lease(lock: dict) -> dict:
    """The lock as a live lease of another session, so device acquire waits for it or picks another device"""
    return {"lease_id": f"orchestra-{lock['name']}", "session": lock["holder_agent"], "host": None, "backend": None,
            "project_root": None, "purpose": f"orchestra lock {lock['name']} until {lock['lease_until']}",
            "acquired_at": None, "last_used": None, "is_expired": False}
