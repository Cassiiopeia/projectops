"""`app send` — copy a local file onto the device and make it show up in the gallery."""
from __future__ import annotations

import shlex
from pathlib import Path, PurePosixPath

from pro_launch.commands.app.app_control import adb_command, control_result, resolve_target, run_tool
from pro_launch.registry import Action
from pro_launch.runtime.output import out

VIDEO_SUFFIXES = (".mp4", ".mov", ".mkv", ".webm", ".3gp")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic")
# Longest one file transfer may take (seconds): a test video can be large
TRANSFER_TIMEOUT_SECONDS = 600


def android_destination(local_file: Path, given_path: str | None) -> str:
    """--path, else the shared media folder matching the file type"""
    if given_path:
        return given_path
    suffix = local_file.suffix.lower()
    folder = "Movies" if suffix in VIDEO_SUFFIXES else "Pictures" if suffix in IMAGE_SUFFIXES else "Download"
    return f"/sdcard/{folder}/{local_file.name}"


def _app_send(args) -> int:
    if not getattr(args, "file", None):
        return out({"ok": False, "code": "args_required", "error": "--file is required",
                    "next": "app send --file clip.mp4  # --path /sdcard/Movies/clip.mp4 to choose the place"})
    local_file = Path(args.file).expanduser()
    if not local_file.is_file():
        return out({"ok": False, "code": "send_file_missing", "error": f"{local_file} is not a file",
                    "next": "Check the path"})
    platform, dev_id, _, err = resolve_target(args, is_package_required=False)
    if err is not None:
        return err
    if platform == "ios":
        ok, detail = run_tool(["xcrun", "simctl", "addmedia", dev_id, str(local_file)])
        destination = "the simulator's photo library"
    else:
        destination = android_destination(local_file, getattr(args, "path", None))
        ok, detail = run_tool(adb_command(dev_id, "shell", f"mkdir -p {shlex.quote(str(PurePosixPath(destination).parent))}"))
        if ok:
            ok, detail = run_tool(adb_command(dev_id, "push", str(local_file), destination), TRANSFER_TIMEOUT_SECONDS)
        if ok:
            ok, detail = run_tool(adb_command(
                dev_id, "shell", "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "
                + shlex.quote(f"file://{destination}")))
    return control_result("send", platform, dev_id, ok, detail, "send_failed", f"send {local_file.name}",
                          "app shot  # open the picker or gallery to see it", "Check free space and the path",
                          destination=destination)


ACTION = Action(name="send", device_use="mutate", run=_app_send)
