"""`xcrun devicectl` calls for a physical iPhone: allowlisted verbs only, JSON output only.

Reboot, settings, pasteboard, simulate, sysdiagnose and every other verb are not reachable through this module.
Answers that miss an expected field count as unknown, never as yes.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ALLOWED_VERBS = (
    ("list", "devices"),
    ("device", "info", "apps"),
    ("device", "info", "lockState"),
    ("device", "info", "processes"),
    ("device", "info", "files"),
    ("device", "install", "app"),
    ("device", "uninstall", "app"),
    ("device", "process", "launch"),
    ("device", "process", "signal"),
    ("device", "capture", "screenshot"),
    ("device", "copy", "from"),
)
# UDID of a physical iPhone (current and pre-2018 form). Simulator UDIDs and Android serials never match
PHONE_UDID_PATTERN = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{16}|[0-9a-f]{40}")
# Longest wait for one short devicectl call (seconds)
SHORT_CALL_SECONDS = 30
TIMEOUT_MARK = "devicectl did not respond"
# Words devicectl prints when the Mac's device service is stuck, not the phone
HUNG_SERVICE_MARKS = (TIMEOUT_MARK, "failed to allocate rsd device", "coredeviceservice")
# Takes the screenshot when devicectl cannot (older iOS)
FALLBACK_CAPTURE_TOOL = "pymobiledevice3"

_DEVICE_CACHE: dict[str, list[dict]] = {}


def command(verb: tuple[str, ...], *args: str, udid: str | None = None, json_path: Path | None = None) -> list[str]:
    """devicectl argument list. ValueError for a verb outside the allowlist"""
    if verb not in ALLOWED_VERBS:
        raise ValueError(f"devicectl verb not allowed: {' '.join(verb)}")
    built = ["xcrun", "devicectl", *verb]
    if udid:
        built += ["--device", udid]
    if json_path:
        built += ["--json-output", str(json_path)]
    return built + list(args)


def call(verb: tuple[str, ...], *args: str, udid: str | None = None,
         timeout: int = SHORT_CALL_SECONDS) -> tuple[bool, dict, str]:
    """(success, `result` of the JSON answer, error text). Never raises for tool failures"""
    with tempfile.TemporaryDirectory() as folder:
        json_path = Path(folder) / "answer.json"
        try:
            done = subprocess.run(command(verb, *args, udid=udid, json_path=json_path), capture_output=True,
                                  text=True, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, {}, f"{TIMEOUT_MARK} ({timeout}s)"
        except OSError as error:
            return False, {}, str(error)
        try:
            answer = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            answer = {}
        result = answer.get("result")
        text = ((done.stderr or "") + (done.stdout or "")).strip()
        error_text = text[-300:] if done.returncode == 0 else _error_line(text)
        return done.returncode == 0, result if isinstance(result, dict) else {}, error_text


def screenshot(udid: str, destination: Path, timeout: int = SHORT_CALL_SECONDS) -> tuple[bool, str]:
    """(is the PNG written, error text). devicectl first; when it cannot (iOS 18), pymobiledevice3 if installed
    The fallback only reads the screen, through its own userspace tunnel (no root)
    """
    ok, _, detail = call(("device", "capture", "screenshot"), "--destination", str(destination), udid=udid,
                         timeout=timeout)
    if ok and destination.is_file():
        return True, ""
    reason = _error_line(detail) or "devicectl wrote no image"
    tool = shutil.which(FALLBACK_CAPTURE_TOOL)
    if not tool:
        return False, f"{reason} ({FALLBACK_CAPTURE_TOOL} is not installed: pipx install {FALLBACK_CAPTURE_TOOL})"
    try:
        done = subprocess.run([tool, "developer", "dvt", "screenshot", "--udid", udid, str(destination)],
                              capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"{reason}; {FALLBACK_CAPTURE_TOOL}: {type(error).__name__}"
    if done.returncode == 0 and destination.is_file():
        return True, ""
    return False, f"{reason}; {FALLBACK_CAPTURE_TOOL}: {_error_line(done.stderr or done.stdout) or 'no image'}"


def _error_line(text: str) -> str:
    """The line that says what went wrong: tools print their usage after it, so the tail alone says nothing"""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return next((line for line in lines if re.search(r"(?i)\berror\b", line)), lines[-1] if lines else "")[:300]


def physical_iphones() -> list[dict]:
    """Paired, reachable physical iPhones > [{udid, name, os_version}]. Simulators and unreachable phones excluded"""
    if "value" not in _DEVICE_CACHE:
        found: list[dict] = []
        if sys.platform == "darwin" and shutil.which("xcrun"):
            ok, result, _ = call(("list", "devices"))
            for device in (result.get("devices") or []) if ok else []:
                hardware = device.get("hardwareProperties") or {}
                connection = device.get("connectionProperties") or {}
                properties = device.get("deviceProperties") or {}
                if (hardware.get("reality") == "physical" and hardware.get("platform") == "iOS"
                        and hardware.get("deviceType") == "iPhone" and connection.get("pairingState") == "paired"
                        and connection.get("tunnelState") != "unavailable" and hardware.get("udid")):
                    found.append({"udid": hardware["udid"], "name": properties.get("name") or hardware["udid"],
                                  "os_version": properties.get("osVersionNumber")})
        _DEVICE_CACHE["value"] = found
    return _DEVICE_CACHE["value"]


def is_iphone(dev_id: str | None) -> bool:
    """Is this id a connected physical iPhone. Other ids never ask devicectl"""
    if not dev_id or not PHONE_UDID_PATTERN.fullmatch(dev_id):
        return False
    return any(phone["udid"] == dev_id for phone in physical_iphones())


def lock_state(udid: str) -> tuple[bool | None, str]:
    """(True locked, False unlocked, None unknown; error text when unknown)"""
    ok, result, error = call(("device", "info", "lockState"), udid=udid)
    required = result.get("passcodeRequired")
    return (required, "") if ok and isinstance(required, bool) else (None, error)


def is_locked(udid: str) -> bool | None:
    """True locked, False unlocked, None unknown"""
    return lock_state(udid)[0]


def is_service_hung(error: str) -> bool:
    """Does this devicectl error come from a stuck CoreDeviceService"""
    return any(mark in error.lower() for mark in HUNG_SERVICE_MARKS)


def installed_apps(udid: str) -> dict[str, dict] | None:
    """{bundle id: app row} of every app on the phone. None when the list could not be read"""
    ok, result, _ = call(("device", "info", "apps"), "--include-all-apps", udid=udid, timeout=60)
    rows = result.get("apps")
    if not ok or not isinstance(rows, list) or not rows:
        return None
    return {row["bundleIdentifier"]: row for row in rows if row.get("bundleIdentifier")}


def process_ids(udid: str, app_url: str) -> list[int] | None:
    """Process ids running from inside the app bundle. None when unknown"""
    ok, result, _ = call(("device", "info", "processes"), udid=udid)
    rows = result.get("runningProcesses")
    if not ok or not isinstance(rows, list):
        return None
    return [row["processIdentifier"] for row in rows
            if str(row.get("executable") or "").startswith(app_url.rstrip("/") + "/")
            and isinstance(row.get("processIdentifier"), int)]
