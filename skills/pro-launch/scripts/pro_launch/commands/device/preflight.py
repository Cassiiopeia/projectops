"""`device preflight` — the check to run before `flutter run` · `adb install` on a phone: who holds the device, and is there a store app of that package.

Same checks as `app install` (device lease · orchestra lock · store app), for commands pro-launch does not run itself (flutter, adb, gradle).
The dispatcher already refused a device another session holds; here the package id of the build is checked against what the device has.
"""
from __future__ import annotations

from pro_launch.commands.device.claims import resolve_device
from pro_launch.runtime.output import out
from pro_launch.runtime.store_app_guard import SIDELOAD_INSTALLERS, installer_of_package


def run_preflight(args) -> int:
    platform, dev_id, err = resolve_device(args)
    if err is not None:
        return err
    package = getattr(args, "package", None)
    if not package:
        return out({"ok": False, "code": "args_required", "error": "--package is required (the applicationId or bundle id the build will have)",
                    "next": "device preflight --device <serial> --package <applicationId, with the flavor or suffix of the dev build>"})
    if platform != "android":
        return out({"ok": True, "code": "ok", "device": dev_id, "package": package, "store_check": "not_available",
                    "summary": "device is not held by another session; the store-app check exists for Android only"})
    is_answered, installer = installer_of_package(dev_id, package)
    if not is_answered:
        return out({"ok": False, "code": "store_check_failed", "device": dev_id, "package": package,
                    "error": f"the installer of {package} on {dev_id} could not be read, so the store check could not run",
                    "next": "check the device with device list, then run the command again"})
    if installer is not None and installer not in SIDELOAD_INSTALLERS and not args.yes:
        return out({"ok": False, "code": "store_app_present", "device": dev_id, "package": package, "installer": installer,
                    "error": f"{package} is installed by {installer} on {dev_id}; a build with this package id would replace it "
                             "(flutter run also uninstalls it first when the signature or version differs)",
                    "next": "Give the build a package id of its own (flavor or applicationIdSuffix) and run the check again with that id. "
                            "Only if the user explicitly wants the existing app replaced, add --yes"})
    return out({"ok": True, "code": "ok", "device": dev_id, "package": package, "installer": installer,
                "summary": "device is free and the package id does not replace a store app: go on with flutter run or adb install"})
