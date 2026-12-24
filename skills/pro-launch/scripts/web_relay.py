"""Resident helper for `web` calls: keeps the browser driver and its connection alive between calls.

Each plain CLI call used to start Python, load every command, start the Playwright driver and attach to the browser (about
2 s before any page work). With the helper, `launch_cli.py web <action>` only sends the arguments to a background process
that already holds the connection and runs the same `main()` there.

Design rules:
- Nothing depends on it. When the helper is missing, stale, switched off (PROJECTOPS_WEB_RELAY=0) or the action is not on
  the list below, the call runs the normal way, so features and failures stay the same.
- The first call after a start (or after the code changed) runs the normal way and starts the helper in the background.
- Listens on 127.0.0.1 only, answers only requests carrying the token written to its info file, exits after idle time.
"""
from __future__ import annotations

import contextlib
import hmac
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
COMMON_ROOT = SCRIPTS_DIR.parents[2] / "scripts"
for _p in (COMMON_ROOT, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from common.projectops_paths import work_dir  # noqa: E402

# Actions that only need the attached page. open/close/login/script/tab/route/viewport/upload/download change the browser
# or run long hand-offs, so they keep the normal path.
RELAY_ACTIONS = frozenset({"find", "inspect", "click", "type", "text", "press", "hover", "select", "check", "scroll",
                           "wait", "shot", "assert", "console", "value", "goto", "dialog"})
# Options that attach extra listeners to the page for one call; the normal path handles them
NORMAL_PATH_OPTIONS = ("--capture-requests", "--help", "-h")
SWITCH_ENV = "PROJECTOPS_WEB_RELAY"
IDLE_SECONDS = 600
START_GUARD_SECONDS = 20
CONNECT_TIMEOUT_SECONDS = 1.0
# Longest a call may run: the web watchdog ends a call by itself at 420 s plus hand-off time
REPLY_TIMEOUT_SECONDS = 1100
MAXIMUM_MESSAGE_BYTES = 16_000_000


def info_file() -> Path:
    return work_dir("launch", should_migrate=False) / "_relay.json"


def code_stamp() -> int:
    """Newest modification time of the code the helper runs, so a changed or updated install is never served by old code."""
    newest = 0
    for folder in (SCRIPTS_DIR / "pro_launch", COMMON_ROOT / "common"):
        for path in folder.rglob("*.py"):
            with contextlib.suppress(OSError):
                newest = max(newest, path.stat().st_mtime_ns)
    return max(newest, Path(__file__).stat().st_mtime_ns)


def eligible(argv: list[str]) -> bool:
    if os.environ.get(SWITCH_ENV, "1") == "0" or len(argv) < 2 or argv[0] != "web":
        return False
    return argv[1] in RELAY_ACTIONS and not any(option in argv for option in NORMAL_PATH_OPTIONS)


def _read_info() -> dict:
    try:
        data = json.loads(info_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _ask(info: dict, message: dict, timeout: float) -> dict | None:
    """One request > reply. None if the helper is unreachable or died before answering."""
    try:
        with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=CONNECT_TIMEOUT_SECONDS) as conn:
            conn.settimeout(timeout)
            conn.sendall((json.dumps({**message, "token": info["token"]}) + "\n").encode("utf-8"))
            buffer = b""
            while not buffer.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    return None
                buffer += chunk
        return json.loads(buffer.decode("utf-8"))
    except (OSError, ValueError, KeyError):
        return None


def _start_helper() -> None:
    """Start the helper in the background (not more often than every START_GUARD_SECONDS across processes)."""
    guard = info_file().with_name("_relay.starting")
    with contextlib.suppress(OSError):
        if time.time() - guard.stat().st_mtime < START_GUARD_SECONDS:
            return
    try:
        guard.parent.mkdir(parents=True, exist_ok=True)
        guard.write_text(str(time.time()), encoding="utf-8")
        flags = {}
        if sys.platform == "win32":
            flags["creationflags"] = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                                      | subprocess.CREATE_NO_WINDOW)
        else:
            flags["start_new_session"] = True
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "serve"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **flags)
    except OSError:  # best effort: without the helper the callers use the direct path
        pass


def _stop_helper(info: dict) -> None:
    """Ask the helper to exit (its driver exits with it); a busy helper takes the request after its current call."""
    _ask(info, {"op": "stop"}, CONNECT_TIMEOUT_SECONDS)
    with contextlib.suppress(OSError):
        info_file().unlink()


def try_forward(argv: list[str]) -> int | None:
    """Run the call in the helper and print its answer. None means: run it the normal way."""
    # Closing the browser also ends the helper, so no driver process is left behind until the idle exit
    if argv[:2] == ["web", "close"] and not any(option in argv for option in NORMAL_PATH_OPTIONS):
        info = _read_info()
        if info:
            _stop_helper(info)
        return None
    if not eligible(argv):
        return None
    info = _read_info()
    if not info:
        _start_helper()
        return None
    if info.get("stamp") != code_stamp():
        _stop_helper(info)
        _start_helper()
        return None
    reply = _ask(info, {"op": "run", "argv": argv, "cwd": os.getcwd(), "env": dict(os.environ)}, REPLY_TIMEOUT_SECONDS)
    if reply is None:
        # The helper is gone (idle exit, crash, or the web watchdog ended it on a hung browser): run normally and restart it
        with contextlib.suppress(OSError):
            info_file().unlink()
        _start_helper()
        return None
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(errors="replace")
    sys.stdout.write(reply.get("out", ""))
    sys.stdout.flush()
    return int(reply.get("rc", 1))


# ── Helper side ────────────────────────────────────────────────────────

def _run_request(request: dict) -> dict:
    import pro_launch.cli as cli
    from pro_launch.commands.web import tabs

    tabs._adopted_tab_name = None  # a session's named tab must not leak into the next caller's call
    sys.argv[0] = str(SCRIPTS_DIR / "launch_cli.py")
    os.chdir(request["cwd"])
    os.environ.clear()
    os.environ.update(request["env"])
    tabs._adopted_tab_name = None  # a session's named tab must not leak into the next caller's call
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        try:
            code = cli.main(request["argv"])
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
        except Exception as error:  # noqa: BLE001 - one bad call must not end the helper
            print(json.dumps({"ok": False, "code": "relay_error", "error": f"{type(error).__name__}: {error}",
                              "next": f"Run it again, or bypass the helper with {SWITCH_ENV}=0"}, ensure_ascii=False))
            code = 1
    return {"rc": code if isinstance(code, int) else 1, "out": buffer.getvalue()}


def serve() -> None:
    from pro_launch.commands.web import session

    existing = _read_info()
    if existing and _ask(existing, {"op": "ping"}, CONNECT_TIMEOUT_SECONDS) is not None:
        return  # a live helper already serves this machine
    session.KEEP_ALIVE = True
    token = secrets.token_hex(16)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    listener.settimeout(5)
    target = info_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"port": listener.getsockname()[1], "token": token, "pid": os.getpid(),
                                  "stamp": code_stamp()}), encoding="utf-8")
    last_used = time.monotonic()
    try:
        while time.monotonic() - last_used < IDLE_SECONDS:
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                if _read_info().get("pid") != os.getpid():
                    break  # another helper owns the info file now: this one is an orphan
                continue
            with conn:
                conn.settimeout(10)
                try:
                    buffer = b""
                    while not buffer.endswith(b"\n") and len(buffer) < MAXIMUM_MESSAGE_BYTES:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        buffer += chunk
                    request = json.loads(buffer.decode("utf-8"))
                except (OSError, ValueError):
                    continue
                if not hmac.compare_digest(str(request.get("token", "")), token):
                    continue
                if request.get("op") == "stop":
                    break
                reply = {"rc": 0, "out": ""} if request.get("op") == "ping" else _run_request(request)
                last_used = time.monotonic()
                with contextlib.suppress(OSError):
                    conn.settimeout(30)
                    conn.sendall((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
    finally:
        listener.close()
        with contextlib.suppress(OSError):
            if _read_info().get("pid") == os.getpid():
                target.unlink()


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        serve()
