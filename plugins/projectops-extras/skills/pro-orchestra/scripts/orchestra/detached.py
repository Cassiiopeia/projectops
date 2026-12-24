"""A process that outlives the command and the turn that started it: `wait` jobs use it, any watcher can"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

CLI_SCRIPT = Path(__file__).resolve().parent.parent / "orchestra_cli.py"


def group_options() -> dict:
    """Popen options that put the child in its own group, so it and what it starts can be stopped together"""
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}


def start_cli(arguments: list) -> int:
    """Run an orchestra_cli.py command detached from this process > its pid"""
    # A hidden console, not none: the programs this process starts would each open a window of their own
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
               else {"start_new_session": True})
    return subprocess.Popen([sys.executable, str(CLI_SCRIPT), *arguments], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options).pid


def process_start(pid: int) -> str | None:
    """Start time (`ps` text, or the Windows creation time), so a reused pid is never taken for the process
    None when the process is gone or cannot be asked
    """
    if os.name == "nt":
        return _windows_process_start(pid)
    try:
        answer = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                errors="replace", env={**os.environ, "LC_ALL": "C"}, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return answer.stdout.strip() or None


# OpenProcess right that is enough for the times and the exit code, and the exit code of a running process
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


def _windows_process_start(pid: int) -> str | None:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        exit_code = wintypes.DWORD()
        # An ended process can still be opened while somebody holds its handle
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != _STILL_ACTIVE:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            return None
        return str(times[0].dwHighDateTime << 32 | times[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)
