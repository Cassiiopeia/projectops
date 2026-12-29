"""Rules of a borrowed iPhone: one user per phone, own builds only, nothing on the phone overwritten.

Every refusal is a dict {code, error, next} that the caller prints as is.
"""
from __future__ import annotations

import os
import plistlib
import re
import time
import zipfile
from pathlib import Path

from common import config as common_config
from common.projectops_paths import work_dir

from pro_launch.runtime import device_claims, device_ledger
from pro_launch.runtime.iphone import devicectl
from pro_launch.runtime.session_identity import session_identity

BACKEND_NAME = "physical_ios"
# A lock list line that ties a lock folder name to a phone: `mini` = iPhone 12 mini <udid>
LOCK_ALIAS_PATTERN = re.compile(r"`([\w-]+)` = [^,;`]*?([0-9A-Fa-f]{8}-[0-9A-Fa-f]{16}|[0-9a-f]{40})")


def refusal(code: str, error: str, next_step: str, **extra) -> dict:
    return {"ok": False, "code": code, "error": error, "next": next_step, **extra}


def external_lock_dir() -> Path:
    """Folder of hand-made phone locks (`<name>.lock/owner`): config launch.devices.external_lock_dir"""
    configured = ((common_config.get_section("launch") or {}).get("devices") or {}).get("external_lock_dir")
    return Path(configured).expanduser() if configured else work_dir("lead") / "phones"


def external_lock(udid: str) -> dict | None:
    """Refusal when a lock folder for this phone belongs to someone else. No folder: None"""
    folder = external_lock_dir()
    if not folder.is_dir():
        return None
    names = {udid}
    try:
        readme = (folder / "README.md").read_text(encoding="utf-8", errors="replace")
        names |= {alias for alias, found in LOCK_ALIAS_PATTERN.findall(readme) if found == udid}
    except OSError:
        pass
    mine = [value[:8] for value in (os.environ.get("PASEO_AGENT_ID"), session_identity()) if value]
    for name in sorted(names):
        lock = folder / f"{name}.lock"
        if not lock.is_dir():
            continue
        try:
            owner = (lock / "owner").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            owner = ""
        if owner and owner.split()[0][:8] in mine:
            continue
        return refusal("device_busy", f"the phone is locked by another worker: {owner or 'owner unknown'} ({lock})",
                       "Do other work and look again later. Never remove another worker's lock")
    return None


def require_borrow(udid: str) -> dict | None:
    """Every action needs this session's own borrow; --yes does not bypass it"""
    if (locked := external_lock(udid)) is not None:
        return locked
    owner = device_claims.check_device_owner(udid)
    if owner is not None:
        return refusal("device_busy", owner["message"], "One user per phone: wait until it is returned")
    key = device_claims.resolve_instance_key(udid)
    entry = device_ledger.read_ledger()["devices"].get(key) or {}
    if not any(device_claims.is_own_lease(lease) for lease in entry.get("leases") or []):
        return refusal("device_not_borrowed", "this session has not borrowed the iPhone",
                       f"device acquire --platform ios --device {udid} --purpose '#issue'")
    device_claims.touch_device(udid, None)
    return None


def require_unlocked(udid: str) -> dict | None:
    locked, error = devicectl.lock_state(udid)
    if locked is False:
        return None
    if locked is None and devicectl.is_service_hung(error):
        return refusal("device_service_hung", f"the Mac's device service does not answer: {error}",
                       "Make sure no xcodebuild, devicectl or flutter run is in progress, run `killall -9 CoreDeviceService` "
                       "(macOS starts it again), then try again. Check the cable and pairing only if it still fails")
    if locked is None:
        return refusal("phone_lock_state_unknown", "could not read the lock state of the phone",
                       "Check the cable, pairing and Developer Mode, then try again")
    return refusal("phone_locked", "the phone is locked", "Ask the user to unlock it and keep the screen on")


def bundle_id_of(build: Path) -> str | None:
    """CFBundleIdentifier of an .app folder or .ipa file"""
    try:
        if build.is_dir():
            data = (build / "Info.plist").read_bytes()
        else:
            with zipfile.ZipFile(build) as archive:
                name = next(n for n in archive.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
                data = archive.read(name)
        return plistlib.loads(data).get("CFBundleIdentifier")
    except (OSError, StopIteration, KeyError, zipfile.BadZipFile, plistlib.InvalidFileException):
        return None


def installed_records(udid: str) -> dict:
    """{bundle id: {session, at, url}}: builds that borrows of this phone put there. url: bundle folder of that copy"""
    return (device_ledger.read_ledger()["devices"].get(udid) or {}).get("installed") or {}


def set_record(udid: str, bundle_id: str, is_installed: bool) -> None:
    def mutate(ledger: dict) -> None:
        entry = ledger["devices"].setdefault(udid, {"leases": [], "settings": []})
        records = entry.setdefault("installed", {})
        if is_installed:
            records[bundle_id] = {"session": session_identity(), "at": time.time()}
        else:
            records.pop(bundle_id, None)
    device_ledger.update_ledger(mutate)


def note_installed_copy(udid: str, bundle_id: str) -> None:
    """Keep the bundle folder of the copy just installed: a later install of the same id gets another one"""
    url = ((devicectl.installed_apps(udid) or {}).get(bundle_id) or {}).get("url")

    def mutate(ledger: dict) -> None:
        record = ((ledger["devices"].get(udid) or {}).get("installed") or {}).get(bundle_id)
        if record is not None and url:
            record["url"] = url
    device_ledger.update_ledger(mutate)


def is_recorded_copy(udid: str, bundle_id: str, present: dict) -> bool:
    """Is the app row the developer build we recorded (not a store app or a replacement under the same id)"""
    url = (installed_records(udid).get(bundle_id) or {}).get("url")
    return present.get("builtByDeveloper") is True and url in (None, present.get("url"))


def is_own_app(udid: str, bundle_id: str) -> bool:
    return (installed_records(udid).get(bundle_id) or {}).get("session") == session_identity()


def require_own_app(udid: str, bundle_id: str) -> dict | None:
    if is_own_app(udid, bundle_id):
        return None
    return refusal("app_not_yours", f"{bundle_id} was not installed by this borrow",
                   "Only builds installed with app install in this session can be launched, stopped or read")


def require_installable(udid: str, bundle_id: str) -> dict | None:
    """Refuse when the same bundle id is on the phone and this session did not put it there (store app data)"""
    apps = devicectl.installed_apps(udid)
    if apps is None:
        return refusal("phone_apps_unknown", "could not list the apps on the phone, so nothing was installed",
                       "Unlock the phone, then run app install again")
    present = apps.get(bundle_id)
    if present is None or (is_own_app(udid, bundle_id) and is_recorded_copy(udid, bundle_id, present)):
        return None
    next_step = "Build the QA app with its own bundle id (for example a .qa suffix) and install that"
    if bundle_id in installed_records(udid) and is_recorded_copy(udid, bundle_id, present):
        next_step += (f". An earlier borrow left this build: only if the user agrees to lose its data, "
                      f"device release --device {udid} --remove-app {bundle_id}")
    return refusal("app_already_on_phone",
                   f"{bundle_id} is already on the phone and this session did not install it; "
                   "installing would overwrite that app and its data", next_step, bundle_id=bundle_id)


def remove_app(udid: str, bundle_id: str) -> bool:
    """Uninstall one build of ours, with its data. Only the recorded developer copy is ever removed"""
    if bundle_id not in installed_records(udid):
        return False
    apps = devicectl.installed_apps(udid)
    if apps is None:
        return False
    present = apps.get(bundle_id)
    if present is not None:
        if not is_recorded_copy(udid, bundle_id, present):
            set_record(udid, bundle_id, False)   # another copy took that id since: forget it, leave it alone
            return False
        ok, _, _ = devicectl.call(("device", "uninstall", "app"), bundle_id, udid=udid, timeout=60)
        if not ok:
            return False
    set_record(udid, bundle_id, False)
    return True


def remove_apps(udid: str, bundle_ids: list[str]) -> dict:
    """Uninstall only the named builds > {removed: [...], left_on_phone: [...]}. left: not removed, for any reason"""
    removed = [bundle_id for bundle_id in bundle_ids if remove_app(udid, bundle_id)]
    return {"removed": removed, "left_on_phone": [bundle_id for bundle_id in bundle_ids if bundle_id not in removed]}


def apps_kept(udid: str) -> list[str]:
    """Builds that borrows installed and that are still on the phone. Every record when the list cannot be read"""
    records = installed_records(udid)
    apps = devicectl.installed_apps(udid) if records else None
    if apps is None:
        return sorted(records)
    return sorted(bundle_id for bundle_id in records
                  if bundle_id in apps and is_recorded_copy(udid, bundle_id, apps[bundle_id]))
