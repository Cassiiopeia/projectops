"""A long devicectl step, watched: lock state and system alerts are checked while it runs.

devicectl has no alert API, so the check is a screenshot whose text is read on this Mac. A step that reaches its
deadline is stopped and reported, so a stuck phone is told to the user within two minutes.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from common.projectops_paths import temp_dir

from pro_launch.runtime.iphone import devicectl

# A step still running after this long is reported as stuck (seconds)
STEP_DEADLINE_SECONDS = 110
# First check, then one every interval (seconds)
FIRST_CHECK_SECONDS = 40
CHECK_INTERVAL_SECONDS = 60
# First build of the screen text reader (seconds)
COMPILE_SECONDS = 120
# Reading one screenshot; the first read loads the recognition model (seconds)
READ_SECONDS = 60
# A line that is exactly one of these is treated as a button of a system alert
ALERT_BUTTONS = ("allow", "don't allow", "don’t allow", "trust", "don't trust", "ok", "install", "open", "not now",
                 "허용", "허용 안 함", "신뢰", "신뢰 안 함", "확인", "설치", "열기", "나중에")
OCR_SCRIPT = Path(__file__).with_name("read_screen_text.swift")


def screen_reader() -> Path | None:
    """The compiled text reader (first build takes tens of seconds, so borrowing a phone builds it ahead)"""
    binary = temp_dir("launch") / f"read-screen-text-{int(OCR_SCRIPT.stat().st_mtime)}"
    if binary.is_file():
        return binary
    binary.parent.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run(["xcrun", "swiftc", "-O", str(OCR_SCRIPT), "-o", str(binary)], capture_output=True,
                              timeout=COMPILE_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return binary if done.returncode == 0 and binary.is_file() else None


def read_screen_text(image: Path) -> list[str]:
    """Text lines of the image; empty when it cannot be read"""
    reader = screen_reader() if shutil.which("xcrun") else None
    if reader is None:
        return []
    try:
        done = subprocess.run([str(reader), str(image)], capture_output=True, text=True,
                              errors="replace", timeout=READ_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in done.stdout.splitlines() if line.strip()] if done.returncode == 0 else []


def alert_buttons_on_screen(udid: str) -> tuple[list[str], Path | None]:
    """(alert button texts seen, screenshot path). The screenshot stays on this computer"""
    image = Path(tempfile.mkdtemp(prefix="projectops-iphone-")) / "screen.png"
    ok, _, _ = devicectl.call(("device", "capture", "screenshot"), "--destination", str(image), udid=udid)
    if not ok or not image.is_file():
        return [], None
    return [line for line in read_screen_text(image) if line.lower() in ALERT_BUTTONS], image


def _problem(udid: str) -> dict | None:
    if devicectl.is_locked(udid):
        return {"code": "phone_locked", "detail": "the phone locked while the step was running",
                "next": "Ask the user to unlock the phone and keep the screen on, then run the step again"}
    buttons, image = alert_buttons_on_screen(udid)
    if not buttons:
        return None
    return {"code": "phone_needs_person", "detail": f"the phone shows a dialog with: {', '.join(buttons)}",
            "screenshot": str(image), "buttons": buttons,
            "next": f"Ask the user to answer the dialog on the phone ({' / '.join(buttons)}), then run the step again"}


def run(udid: str, arguments: list[str], log_path: Path | None = None, run_seconds: int | None = None,
        clock=time.monotonic) -> dict:
    """Run one devicectl command and watch it > {is_ok, code, detail, ...}.

    run_seconds: the command is meant to keep running (console log) and is stopped after that long, as a success.
    """
    output = log_path or Path(tempfile.mkdtemp(prefix="projectops-iphone-")) / "step.log"
    deadline = run_seconds or STEP_DEADLINE_SECONDS
    started = clock()
    next_check = started + FIRST_CHECK_SECONDS
    with open(output, "wb") as stream:
        process = subprocess.Popen(arguments, stdout=stream, stderr=subprocess.STDOUT)
        try:
            while True:
                try:
                    process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if clock() - started >= deadline:
                    if run_seconds:
                        return {"is_ok": True, "code": "ok", "detail": f"stopped after {run_seconds}s"}
                    problem = _problem(udid) or {
                        "code": "phone_step_stuck", "detail": f"no answer after {deadline}s",
                        "next": "Look at the phone (a dialog may be waiting), then run the step again"}
                    return {"is_ok": False, **problem}
                if clock() >= next_check:
                    next_check += CHECK_INTERVAL_SECONDS
                    if (problem := _problem(udid)) is not None:
                        return {"is_ok": False, **problem}
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if process.returncode == 0:
        return {"is_ok": True, "code": "ok", "detail": ""}
    text = output.read_text(encoding="utf-8", errors="replace").strip()[-400:]
    return {"is_ok": False, "code": "phone_step_failed", "detail": text}
