"""`app install` — install a build on the device (Android .apk, iOS simulator .app) (#924)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from pro_launch.commands.app.app_control import resolve_target
from pro_launch.registry import Action
from pro_launch.runtime.android_device import host_pressure_fields, install_apk
from pro_launch.runtime.output import add_response_fields, out
from pro_launch.runtime.store_app_guard import check_store_overwrite

# Maximum wait for one simctl install (seconds)
IOS_INSTALL_TIMEOUT_SECONDS = 300


def _install_ios(udid: str, app_path: Path) -> dict:
    try:
        r = subprocess.run(["xcrun", "simctl", "install", udid, str(app_path)], capture_output=True,
                           text=True, errors="replace", timeout=IOS_INSTALL_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return {"is_ok": False, "code": "device_unresponsive", "step": "install",
                "detail": f"did not respond ({IOS_INSTALL_TIMEOUT_SECONDS}s)", **host_pressure_fields(),
                "next": f"device reboot --device {udid}"}
    except OSError as error:
        return {"is_ok": False, "code": "install_failed", "step": "install", "detail": str(error)}
    if r.returncode != 0:
        return {"is_ok": False, "code": "install_failed", "step": "install",
                "detail": ((r.stderr or "") + (r.stdout or "")).strip()[-300:]}
    return {"is_ok": True, "code": "ok", "step": "install", "detail": "Success", "retried": False}


def _failure_summary(build_name: str, result: dict) -> str:
    """One-line install failure. If storage is full, the cause and remaining space (#1175)"""
    if result["code"] != "insufficient_storage":
        return f"{build_name} install failed ({result['step']})"
    storage = result.get("data_storage")
    free = f" ({storage['free_megabytes']} MB free, {storage['used_percent']}% used)" if storage else ""
    return f"{build_name} install failed: the device's /data storage is full{free}"


def _invalid_path(code: str, error: str, hint: str) -> int:
    return out({"ok": False, "code": code, "error": error, "next": hint})


def _app_install(args) -> int:
    if not getattr(args, "path", None):
        # --file parses on the shared app parser (it belongs to app flow), so say it is not the install option
        error = "--path is required" + (" (--file is the app flow option; install takes the build with --path)"
                                        if getattr(args, "file", None) else "")
        return _invalid_path("args_required", error,
                             "app install --device $DEV --path build/app-debug.apk  (iOS simulator: the Runner.app folder)")
    platform, dev_id, package_hint, err = resolve_target(args, is_package_required=False)
    if err is not None:
        return err
    build_path = Path(args.path).expanduser()
    if not build_path.exists():
        return _invalid_path("install_path_missing", f"{build_path} does not exist", "Check the path and that the build was made first")
    suffix = build_path.suffix.lower()
    is_valid_build = (suffix == ".apk" and build_path.is_file()) if platform == "android" else \
        (suffix == ".app" and build_path.is_dir())
    if not is_valid_build:
        expected = "an .apk file" if platform == "android" else "an .app folder (simulator build — an .ipa is for real devices and cannot be installed)"
        return _invalid_path("install_path_invalid", f"{platform} installs {expected}: {build_path}",
                             "Use the output of flutter build apk --debug / xcodebuild -sdk iphonesimulator")
    # Android: an app a store installed under the same package id is never replaced (--yes only when the user says so)
    if platform == "android":
        overwrite = check_store_overwrite(dev_id, build_path.resolve(), package_hint)
        if overwrite and overwrite["code"] == "store_check_skipped":
            add_response_fields({"store_check": overwrite})
        elif overwrite and not getattr(args, "yes", False):
            return out({"ok": False, "device": dev_id, "path": str(build_path), "error": overwrite["message"],
                        **{key: overwrite[key] for key in ("code", "package", "installer", "next")}})
    result = install_apk(dev_id, build_path.resolve()) if platform == "android" else \
        _install_ios(dev_id, build_path.resolve())
    common = {"action": "install", "platform": platform, "device": dev_id, "path": str(build_path)}
    if result["is_ok"]:
        return out({"ok": True, "code": "ok", **common, "retried": result.get("retried", False),
                    "summary": f"{build_path.name} installed", "next": "app launch  # start the installed app"})
    return out({"ok": False, "code": result["code"], **common, "step": result["step"],
                "error": f"{result['step']} step failed: {result['detail']}",
                "retried": result.get("retried", False),
                **{k: result[k] for k in ("resources", "host_advice", "data_storage") if k in result},
                "summary": _failure_summary(build_path.name, result),
                "next": result.get("next") or "Check the device state with device list and try again"})


def _configure(p) -> None:
    p.add_argument("--path", default=None, help="install: build to install — Android .apk file · iOS simulator .app folder")


ACTION = Action(name="install", device_use="mutate", run=_app_install, configure=_configure)
