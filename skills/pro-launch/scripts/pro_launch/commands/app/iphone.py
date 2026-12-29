"""`app` actions on a physical iPhone: install, launch, terminate, relaunch, shot, pull. Own builds only.

Entered only after the dispatcher confirmed this session's borrow; every action checks the lock state first.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pro_launch.runtime.context import project_root
from pro_launch.runtime.devices import load_devices
from pro_launch.runtime.iphone import devicectl, guards, watched
from pro_launch.runtime.output import out, set_area, set_target
from pro_launch.runtime.shots import finish_shot, shot_target

SUPPORTED_ACTIONS = ("install", "launch", "terminate", "relaunch", "shot", "pull")
# Longest console capture in one launch (seconds)
CONSOLE_MAXIMUM_SECONDS = 600
# Most crash reports copied in one pull
CRASH_REPORT_MAXIMUM = 10
PRIVACY_NOTE = ("This file can show private content of a real phone: it stays on this computer. "
                "Crop or blur it before sharing, and never upload it without being asked")


def unsupported(udid: str, action: str) -> int:
    return out({"ok": False, "code": "ios_physical_unsupported", "action": action, "platform": "ios", "device": udid,
                "error": f"app {action} is not available on a physical iPhone (no tap, type, swipe or screen tree)",
                "next": f"Supported: {' · '.join(SUPPORTED_ACTIONS)}. Use a simulator for the rest, or ask a person"})


def _failed(action: str, udid: str, problem: dict) -> int:
    return out({"action": action, "platform": "ios", "device": udid, **problem,
                "ok": False, "error": problem.get("error") or problem.get("detail")})


def _done(action: str, udid: str, summary: str, next_step: str | None, **extra) -> int:
    return out({"ok": True, "code": "ok", "action": action, "platform": "ios", "device": udid, **extra,
                "summary": summary, "next": next_step})


def _package(args) -> str | None:
    return (getattr(args, "pkg", None) or os.environ.get("PKG")
            or load_devices(project_root(args))["package"])


def _install(args, udid: str) -> int:
    build = Path(getattr(args, "path", None) or "").expanduser()
    bundle_id = guards.bundle_id_of(build) if getattr(args, "path", None) and build.exists() else None
    if not bundle_id or build.suffix.lower() not in (".app", ".ipa"):
        return _failed("install", udid, guards.refusal(
            "install_path_invalid", "--path must be a device build (.app folder or .ipa) with an Info.plist",
            "flutter build ipa --debug, or xcodebuild -sdk iphoneos, then pass the result with --path"))
    if (problem := guards.require_installable(udid, bundle_id)) is not None:
        return _failed("install", udid, problem)
    # Recorded before the install, so an interrupted run still knows the build is ours
    guards.set_record(udid, bundle_id, True)
    result = watched.run(udid, devicectl.command(("device", "install", "app"), str(build.resolve()), udid=udid))
    if not result.pop("is_ok"):
        apps = devicectl.installed_apps(udid)
        if apps is not None and bundle_id not in apps:
            guards.set_record(udid, bundle_id, False)
        return _failed("install", udid, result)
    guards.note_installed_copy(udid, bundle_id)
    return _done("install", udid, f"{build.name} installed", f"app launch --device {udid} --pkg {bundle_id}",
                 package=bundle_id)


def _stop(udid: str, bundle_id: str) -> tuple[bool, bool | None]:
    """(success, was running)"""
    app = (devicectl.installed_apps(udid) or {}).get(bundle_id) or {}
    ids = devicectl.process_ids(udid, app["url"]) if app.get("url") else None
    if ids is None:
        return False, None
    stopped = [devicectl.call(("device", "process", "signal"), "--pid", str(pid), "--signal", "15", udid=udid)[0]
               for pid in ids]
    return all(stopped), bool(ids)


def _terminate(args, udid: str, bundle_id: str) -> int:
    ok, was_running = _stop(udid, bundle_id)
    if not ok:
        return _failed("terminate", udid, guards.refusal("terminate_failed", "could not stop the app",
                                                         "Check that the phone is unlocked and try again"))
    return _done("terminate", udid, f"terminate {bundle_id}", "app launch  # start it again",
                 package=bundle_id, was_running=was_running)


def _launch(args, udid: str, bundle_id: str, action: str = "launch") -> int:
    seconds = getattr(args, "console_seconds", None)
    console = ["--console"] if seconds else []
    log_path = Path(tempfile.mkdtemp(prefix="projectops-iphone-")) / "console.log" if seconds else None
    command = devicectl.command(("device", "process", "launch"), "--terminate-existing", *console, bundle_id, udid=udid)
    result = watched.run(udid, command, log_path=log_path,
                         run_seconds=min(seconds, CONSOLE_MAXIMUM_SECONDS) if seconds else None)
    if not result.pop("is_ok"):
        return _failed(action, udid, result)
    extra = {"package": bundle_id, **({"log_file": str(log_path), "privacy": PRIVACY_NOTE} if log_path else {})}
    return _done(action, udid, f"{action} {bundle_id}", f"app shot --device {udid}", **extra)


def _shot(args, udid: str) -> int:
    raw, explicit = shot_target(project_root(args), args.out or getattr(args, "shot", None))
    ok, detail = devicectl.screenshot(udid, raw, timeout=60)
    if not ok:
        return _failed("shot", udid, guards.refusal("capture_failed", detail,
                                                    "Check that the phone is unlocked and the screen is on"))
    final = finish_shot(raw, explicit, args)
    return _done("shot", udid, f"Captured the iPhone screen: {final.name}", "Read the image to decide the next action",
                 file=str(final), privacy=PRIVACY_NOTE)


def _copy(udid: str, source: str, destination: Path, domain: str, identifier: str | None) -> dict:
    arguments = ["--source", source, "--destination", str(destination), "--domain-type", domain]
    if identifier:
        arguments += ["--domain-identifier", identifier]
    return watched.run(udid, devicectl.command(("device", "copy", "from"), *arguments, udid=udid))


def _crash_report_names(udid: str, bundle_id: str) -> list[str] | None:
    """Crash reports of our app only (other apps' reports are never copied)"""
    app = (devicectl.installed_apps(udid) or {}).get(bundle_id) or {}
    executable = str(app.get("url") or "").rstrip("/").rsplit("/", 1)[-1].removesuffix(".app")
    ok, result, _ = devicectl.call(("device", "info", "files"), "--domain-type", "systemCrashLogs", udid=udid)
    rows = result.get("files")
    if not executable or not ok or not isinstance(rows, list):
        return None
    names = [str(row.get("relativePath") or row.get("name") or "") for row in rows]
    return sorted(name for name in names
                  if name.rsplit("/", 1)[-1].startswith((executable + "-", executable + "_")))


def _pull(args, udid: str, bundle_id: str) -> int:
    target = getattr(args, "out", None)
    folder = Path(target).expanduser() if target else Path(tempfile.mkdtemp(prefix="projectops-iphone-"))
    folder.mkdir(parents=True, exist_ok=True)
    if getattr(args, "domain", None) == "crashlogs":
        names = _crash_report_names(udid, bundle_id)
        if names is None:
            return _failed("pull", udid, guards.refusal("phone_files_unknown", "could not list the crash reports",
                                                        "Check that the phone is unlocked and try again"))
        copies = [(name, "systemCrashLogs", None) for name in names[-CRASH_REPORT_MAXIMUM:]]
    elif getattr(args, "source", None):
        copies = [(args.source, "appDataContainer", bundle_id)]
    else:
        return _failed("pull", udid, guards.refusal("args_required", "--source is required (path inside the app's data)",
                                                    "app pull --source Documents/log.txt, or --domain crashlogs"))
    for source, domain, identifier in copies:
        result = _copy(udid, source, folder / Path(source).name, domain, identifier)
        if not result.pop("is_ok"):
            return _failed("pull", udid, result)
    return _done("pull", udid, f"Copied {len(copies)} item(s) to {folder}", "Read the files", folder=str(folder),
                 files=[source for source, _, _ in copies], privacy=PRIVACY_NOTE)


def run(action: str, args, udid: str) -> int:
    set_area("ios")
    problem = guards.require_unlocked(udid)
    # shot only reads: go on when the lock state is unreadable (iOS 18 phones devicectl cannot attach to)
    if problem is not None and not (action == "shot" and problem["code"] == "phone_lock_state_unknown"):
        return _failed(action, udid, problem)
    if action == "install":
        return _install(args, udid)
    if action == "shot":
        return _shot(args, udid)
    bundle_id = _package(args)
    if not bundle_id:
        return _failed(action, udid, guards.refusal("package_required", "No target app", "--pkg <bundle ID>"))
    set_target(app=bundle_id)
    if (problem := guards.require_own_app(udid, bundle_id)) is not None:
        return _failed(action, udid, problem)
    if action == "terminate":
        return _terminate(args, udid, bundle_id)
    if action == "pull":
        return _pull(args, udid, bundle_id)
    return _launch(args, udid, bundle_id, action)
