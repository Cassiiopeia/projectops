"""Front app check before screen input: a tap must not land in another app (#2453). `--any-app` turns it off."""
from __future__ import annotations

import os

from pro_launch.runtime import foreground
from pro_launch.runtime.context import project_root
from pro_launch.runtime.devices import load_devices
from pro_launch.runtime.output import add_response_fields, out

# Runtime permission dialogs: allowed over a running target app, which is what asked for the permission
PERMISSION_DIALOG_PACKAGES = ("com.android.permissioncontroller", "com.google.android.permissioncontroller",
                              "com.android.packageinstaller", "com.google.android.packageinstaller")
# Focused window name prefix of an app's own dropdown or menu: it carries no package
POPUP_WINDOW_PREFIX = "PopupWindow"


def expected_package(args) -> str | None:
    """--pkg > $PKG > device bind package"""
    return (getattr(args, "pkg", None) or os.environ.get("PKG")
            or load_devices(project_root(args))["package"])


def _warn(state: str, warning: str) -> None:
    add_response_fields({"front_app_check": state, "front_app_warning": warning})


def _is_android_target_in_front(front: dict, serial: str, package: str) -> bool:
    if front["is_crashed"] or front["is_not_responding"]:
        return False
    if front["package"] == package:
        return True
    if front["package"] in PERMISSION_DIALOG_PACKAGES:
        return foreground.android_app_is_running(serial, package) is True
    is_own_popup = str(front["window"] or "").startswith(POPUP_WINDOW_PREFIX)
    return is_own_popup and front["resumed_package"] == package


def refusal(args, platform: str, dev_id: str) -> dict | None:
    """None when input may be sent, else the refusal payload. Unverifiable cases that proceed add a warning."""
    if getattr(args, "any_app", False):
        _warn("off", "--any-app: input was sent without checking the app in front")
        return None
    package = expected_package(args)
    if not package:
        _warn("skipped", "No target app (--pkg / $PKG / device bind): input was sent without checking the app in front")
        return None
    base = {"ok": False, "action": args.action, "device": dev_id, "package": package}
    next_hint = (f"app shot  # see what is in front; if a person is using the device, stop and ask. "
                 f"Else app launch --pkg {package}. For a system dialog or another app you mean to touch, add --any-app")
    if platform == "android":
        front = foreground.read_android_foreground(dev_id)
        if not front["is_readable"]:
            return {**base, "code": "front_app_unreadable", "next": next_hint,
                    "error": "Could not read the app in front, so nothing was sent"}
        if _is_android_target_in_front(front, dev_id, package):
            return None
        covering = foreground.blocking_activity_of(front)
        return {**base, "code": "not_foreground", "next": next_hint,
                "foreground_package": front["package"] or front["resumed_package"], "blocking_activity": covering,
                "error": f"{package} is not in front ({covering}), so nothing was sent"}
    # iOS simulator: the front app cannot be read, only whether the target is running
    if foreground.ios_app_is_running(dev_id, package) is False:
        return {**base, "code": "not_foreground", "next": next_hint,
                "error": f"{package} is not running, so nothing was sent"}
    _warn("unverified", "iOS cannot report the front app: only checked that the target app is not stopped")
    return None


def refuse(args, platform: str, dev_id: str) -> int | None:
    """refusal() as an emitted response"""
    payload = refusal(args, platform, dev_id)
    return None if payload is None else out(payload)
