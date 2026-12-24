"""A process that outlives the command and the turn that started it: `wait` jobs use it, any watcher can"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import job_object

CLI_SCRIPT = Path(__file__).resolve().parent.parent / "orchestra_cli.py"


def group_options() -> dict:
    """Popen options that put the child in its own group, so it and what it starts can be stopped together"""
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}


def start_cli(arguments: list) -> int:
    """Run an orchestra_cli.py command detached from this process > its pid"""
    # A hidden console, not none: the programs this process starts would each open a window of their own
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
               else {"start_new_session": True})
    command = [sys.executable, str(CLI_SCRIPT), *arguments]
    options.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt" and os.environ.get(job_object.INSIDE_VARIABLE):
        # Started from inside a grouped job: ending that job must not end orchestra's own processes
        try:
            return subprocess.Popen(command, **{**options, "creationflags": options["creationflags"]
                                                | subprocess.CREATE_BREAKAWAY_FROM_JOB}).pid
        except OSError:
            pass  # an outer job forbids leaving: start it as a member
    return subprocess.Popen(command, **options).pid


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


# Rounds of ending a tree (ask, then force twice) and the seconds each may take to take effect
END_ROUNDS = (False, True, True)
END_WAIT_SECONDS = 1.0


def end_tree(pid: int, started: str, group_id: int | None = None) -> list | None:
    """End the process that is still (pid, started), everything under it and, on POSIX, its process group
    > the pids that would not end; None when the processes could not be listed (only the root was signalled)
    A child whose parent ended before this call is found through the group only; on Windows job_object covers it
    """
    if process_start(pid) not in (None, started):
        return []  # another process has this pid now: nothing under it is ours
    family = {pid: started}
    for is_forced in END_ROUNDS:
        table = _process_table()
        if table is None:
            _signal_process(pid, started, True)
            return None
        _add_members(family, table, group_id)
        living = _living(family, table)
        if not living:
            break
        for member in living:
            _signal_process(member, family[member], is_forced)
        deadline = time.monotonic() + END_WAIT_SECONDS
        while time.monotonic() < deadline and any(process_start(member) == family[member] for member in living):
            time.sleep(0.1)
    table = _process_table()
    return None if table is None else _living(family, table)


def _add_members(family: dict, table: dict, group_id: int | None) -> None:
    """Add children of members (on Windows only those born after their parent: a parent pid can be reused) and the group"""
    found = True
    while found:
        found = False
        for pid, (parent, group, _) in table.items():
            if pid in family or pid == os.getpid() or not (parent in family or group_id and group == group_id):
                continue
            started = process_start(pid)
            if started is None or os.name == "nt" and int(started) < int(family[parent]):
                continue
            family[pid] = started
            found = True


def _living(family: dict, table: dict) -> list:
    """Members still running as themselves; an ended one its parent has not collected yet (state Z) is not"""
    return [pid for pid, started in family.items()
            if not table.get(pid, (0, 0, ""))[2].startswith("Z") and process_start(pid) == started]


def _signal_process(pid: int, started: str, is_forced: bool) -> None:
    if process_start(pid) != started:
        return
    try:
        # Windows has one way to end a process: os.kill with any signal but the console events terminates it
        os.kill(pid, signal.SIGKILL if is_forced and os.name != "nt" else signal.SIGTERM)
    except OSError:
        pass  # gone, or not ours to end: end_tree reports what is left


def _process_table() -> dict | None:
    """pid > (parent pid, process group, state); group and state are empty on Windows. None when it cannot be read"""
    if os.name == "nt":
        return _windows_process_table()
    try:
        listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,stat="], capture_output=True, text=True,
                                 errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    rows = [line.split() for line in listing.stdout.splitlines()]
    table = {int(row[0]): (int(row[1]), int(row[2]), row[3]) for row in rows if len(row) >= 4}
    return table or None


def _windows_process_table() -> dict | None:
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("name", wintypes.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    snapshot = kernel.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        return None
    try:
        entry = Entry(size=ctypes.sizeof(Entry))
        table = {}
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            table[entry.pid] = (entry.parent, None, "")
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return table or None
    finally:
        kernel.CloseHandle(snapshot)


_SNAPSHOT_PROCESSES = 0x2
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
