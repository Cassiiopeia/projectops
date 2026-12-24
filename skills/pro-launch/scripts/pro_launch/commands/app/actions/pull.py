"""`app pull` — copy files off a device: shared storage and a debuggable app's data on Android, own-app data on a physical iPhone."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

from pro_launch.commands.app.app_control import adb_command, control_result, resolve_target, run_tool, unsupported_response
from pro_launch.registry import Action
from pro_launch.runtime.devices import pick_device
from pro_launch.runtime.output import out

# Android paths any app's files can be read from without its data folder
SHARED_STORAGE_PREFIXES = ("/sdcard/", "/storage/")
# Longest one file transfer may take (seconds)
TRANSFER_TIMEOUT_SECONDS = 600


def _destination_folder(args) -> Path:
    given = getattr(args, "out", None)
    folder = Path(given).expanduser() if given else Path(tempfile.mkdtemp(prefix="projectops-pull-"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _pull_app_data(dev_id: str, package: str, source: str, target: Path) -> tuple[bool, str]:
    """One file from a debuggable app's data folder through run-as, written only when the read succeeded"""
    command = adb_command(dev_id, "exec-out", "run-as", package, "cat", source)
    if not command:
        return False, "adb not found (check adb_path in doctor)"
    try:
        r = subprocess.run(command, capture_output=True, timeout=TRANSFER_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    head = r.stdout[:200].decode("utf-8", "replace")
    if r.returncode != 0 or head.startswith(("run-as:", "cat:")):
        return False, (r.stderr.decode("utf-8", "replace") or head).strip()[-300:]
    target.write_bytes(r.stdout)
    return True, ""


def _app_pull(args) -> int:
    # A physical iPhone is handled by the dispatcher before this; anything else lands here
    platform, dev_id, _ = pick_device(args.device)
    if platform != "android":
        return unsupported_response(platform or "unknown", dev_id or args.device or os.environ.get("DEV") or "", "pull",
                                    "app pull works on Android and on a physical iPhone",
                                    "simulator: xcrun simctl get_app_container")
    source = getattr(args, "source", None)
    if not source:
        return out({"ok": False, "code": "args_required", "error": "--source is required",
                    "next": "app pull --source /sdcard/Movies/clip.mp4  # or a path in a debuggable app's data with --pkg"})
    is_shared = source.startswith(SHARED_STORAGE_PREFIXES)
    platform, dev_id, package, err = resolve_target(args, is_package_required=not is_shared)
    if err is not None:
        return err
    target = _destination_folder(args) / PurePosixPath(source).name
    if is_shared:
        ok, detail = run_tool(adb_command(dev_id, "pull", source, str(target)), TRANSFER_TIMEOUT_SECONDS)
    else:
        ok, detail = _pull_app_data(dev_id, package, source, target)
    return control_result("pull", platform, dev_id, ok, detail, "pull_failed", f"copy {PurePosixPath(source).name}",
                          "Read the file", "Shared files start with /sdcard/; app data needs a debuggable build",
                          file=str(target) if ok else None)


def _configure(p) -> None:
    p.add_argument("--source", default=None,
                   help="pull: a /sdcard/... path, or a path inside the app's data (Android debug build, physical iPhone)")
    p.add_argument("--domain", choices=("app", "crashlogs"), default="app",
                   help="pull: app data (default) or this app's crash reports (physical iPhone)")


ACTION = Action(name="pull", device_use="read", run=_app_pull, configure=_configure)
