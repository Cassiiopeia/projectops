"""`device release` / `device shutdown` — release and power off what this lease booted / power off (#953). Borrowing is acquire.py.

release: revert settings > delete lease > power off if this lease booted it and no other ownership remains.
"""
from __future__ import annotations

from pro_launch.commands.device.claims import refuse_other_session_owner, resolve_device, run_restore_commands
from pro_launch.runtime import device_backends, device_claims, device_ledger
from pro_launch.runtime.iphone import guards
from pro_launch.runtime.output import out
from pro_launch.runtime.session_identity import session_identity


def _release_one(dev_id: str, lease_id: str | None, is_keep_booted: bool, apps_to_remove: tuple[str, ...] = ()) -> dict:
    """Release one lease > result row {device, released, restored, shutdown, shutdown_reason}."""
    # End of an iPhone borrow: only the named builds come off the phone; the lock is returned either way
    phone_apps = {}
    owner = device_claims.device_owner(dev_id)
    if owner and owner["backend"] == guards.BACKEND_NAME and owner["session"] == session_identity():
        apps = guards.remove_apps(dev_id, apps_to_remove)
        apps["kept_on_phone"] = guards.apps_kept(dev_id)
        phone_apps = {"apps": apps}
    released = device_claims.release_device(dev_id, lease_id)
    if released is None:
        return {"device": dev_id, "released": False, "restored": [], "shutdown": False, "shutdown_reason": "no_lease"}
    restored = [run_restore_commands(setting) for setting in released["settings"]]
    lease, key = released["lease"], released["owner"]["key"]
    entry = device_ledger.read_ledger()["devices"].get(key) or {}
    is_pool_booted = bool(lease.get("is_booted_by_lease") or entry.get("pool_booted_at"))
    reason = ("keep_booted" if is_keep_booted else "another_lease" if released["remaining_live_leases"]
              else "not_booted_by_lease" if not is_pool_booted or not lease.get("backend") else None)
    is_shut = False
    if reason is None:
        result = device_backends.backend_named(lease["backend"]).shutdown(key, lease.get("instance"))
        is_shut, reason = result["is_ok"], None if result["is_ok"] else f"shutdown_failed: {result['detail']}"
        if is_shut:
            device_claims.set_pool_booted(key, False)
    return {**phone_apps, "device": dev_id, "key": key, "released": True, "restored": restored, "shutdown": is_shut,
            "shutdown_reason": reason}


def _resolve_for_release(args):
    """Devices to release: attached devices > ledger keys as is (powered-off devices are missing from adb/simctl lists but leases remain)."""
    platform, dev_id, err = resolve_device(args)
    if err is None:
        return platform, dev_id, None
    if args.device and device_claims.device_owner(args.device) is not None:
        return None, args.device, None
    return platform, dev_id, err


def _release_next(dev_id: str, row: dict, has_failed_restore: bool) -> str | None:
    if has_failed_restore:
        return "For settings that could not be restored, run failed_command yourself"
    if not (row.get("apps") or {}).get("kept_on_phone"):
        return None
    return ("Apps in apps.kept_on_phone and their data stay on the phone. Show them to the user; to delete one they choose: "
            f"device acquire --platform ios --device {dev_id} --purpose <why>, "
            f"then device release --device {dev_id} --remove-app <bundle id>")


def run_release(args) -> int:
    apps_to_remove = getattr(args, "remove_app", None) or []
    if getattr(args, "all", False) and apps_to_remove:
        return out({"ok": False, "code": "bad_args", "action": "release",
                    "error": "--remove-app names apps on one phone, so it does not go with --all",
                    "next": "device release --device <udid> --remove-app <bundle id>"})
    if getattr(args, "all", False):
        rows = [_release_one(lease.get("instance") or key, lease.get("lease_id"), args.keep_booted)
                for key, lease in device_claims.leases_of_session(session_identity())]
        failed = [r for row in rows for r in row["restored"] if not r["is_ok"]]
        return out({"ok": not failed, "code": "restore_failed" if failed else "ok", "action": "release", "all": True,
                    "released": rows, "summary": f"Returned {len(rows)} leases of this session · shut down {sum(r['shutdown'] for r in rows)}",
                    "next": "For settings that could not be restored, run failed_command yourself" if failed else None})
    platform, dev_id, err = _resolve_for_release(args)
    if err is not None:
        return err
    existing = device_claims.device_owner(dev_id)
    if existing is None:
        return out({"action": "release", "platform": platform, "device": dev_id, "released": False,
                    "summary": "No claim recorded", "next": None})
    # A borrowed iPhone is returned only by its owner while that process lives: --yes does not bypass it
    is_forced = args.yes and existing["backend"] != guards.BACKEND_NAME
    if existing["is_live"] and existing["session"] != session_identity() and not is_forced:
        return refuse_other_session_owner(dev_id, "release")
    row = _release_one(dev_id, getattr(args, "lease", None), args.keep_booted, apps_to_remove)
    failed = [r for r in row["restored"] if not r["is_ok"]]
    return out({"ok": not failed, "code": "restore_failed" if failed else "ok", "action": "release",
                "platform": platform, **row,
                "summary": f"Returned {dev_id} · restored settings {len(row['restored']) - len(failed)}/{len(row['restored'])}"
                           + (" · shut down" if row["shutdown"] else ""),
                "error": failed[0]["detail"] if failed else None,
                "next": _release_next(dev_id, row, bool(failed))})


def run_shutdown(args) -> int:
    platform, dev_id, err = resolve_device(args)
    if err is not None:
        return err
    if not args.yes and (refusal := refuse_other_session_owner(dev_id, "shutdown")) is not None:
        return refusal
    key = device_claims.resolve_instance_key(dev_id)
    facts = next((f for f in device_backends.all_device_facts(platform) if dev_id in (f.key, f.instance)), None)
    if facts is None:
        return out({"ok": False, "code": "no_device", "device": dev_id, "next": "See the list with devices"})
    backend = device_backends.backend_named(facts.backend)
    if not backend.capabilities.can_shutdown:
        return out({"ok": False, "code": "not_supported", "device": dev_id, "error": "This device cannot be shut down (physical device)",
                    "next": None})
    result = backend.shutdown(facts.key, facts.instance)
    if not result["is_ok"]:
        return out({"ok": False, "code": "shutdown_failed", "device": dev_id, "error": result["detail"],
                    "next": "Check the state with device list"})
    # Keep the lease — so setting-revert records are not lost (release via device release)
    device_claims.set_pool_booted(key, False)
    return out({"action": "shutdown", "platform": platform, "device": dev_id, "key": facts.key,
                "summary": f"Shut down {facts.name}", "next": None})
