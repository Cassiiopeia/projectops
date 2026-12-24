"""Windows Job Object around a command: everything it starts stays a member, also after a middle parent ended

The job has no kill-on-close limit: it changes nothing about how long the command lives, it only lets it be ended.
Its name lasts while some process holds a handle, so the command's first process gets one too.
"""
from __future__ import annotations

import os
import subprocess
import time
import uuid

# Set for the commands of a grouped job: what orchestra itself starts detached from there leaves the group
INSIDE_VARIABLE = "PROJECTOPS_GROUPED_JOB"
END_WAIT_SECONDS = 5.0
_CREATE_SUSPENDED = 0x4
_BREAKAWAY_OK = 0x800
_EXTENDED_LIMITS, _PROCESS_ID_LIST = 9, 3
_TERMINATE_AND_QUERY = 0x8 | 0x4
_DUPLICATE_SAME_ACCESS = 0x2
_SNAPSHOT_THREADS = 0x4
_THREAD_SUSPEND_RESUME = 0x2
_MAX_LISTED = 1024


def _kernel():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, boolean, pointer = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.c_void_p
    for name, result, arguments in (
            ("CreateJobObjectW", handle, (pointer, wintypes.LPCWSTR)),
            ("OpenJobObjectW", handle, (dword, boolean, wintypes.LPCWSTR)),
            ("SetInformationJobObject", boolean, (handle, ctypes.c_int, pointer, dword)),
            ("QueryInformationJobObject", boolean, (handle, ctypes.c_int, pointer, dword, pointer)),
            ("AssignProcessToJobObject", boolean, (handle, handle)),
            ("TerminateJobObject", boolean, (handle, wintypes.UINT)),
            ("GetCurrentProcess", handle, ()),
            ("DuplicateHandle", boolean, (handle, handle, handle, pointer, dword, boolean, dword)),
            ("CreateToolhelp32Snapshot", handle, (dword, dword)),
            ("Thread32First", boolean, (handle, pointer)),
            ("Thread32Next", boolean, (handle, pointer)),
            ("OpenThread", handle, (dword, boolean, dword)),
            ("ResumeThread", dword, (handle,)),
            ("CloseHandle", boolean, (handle,))):
        function = getattr(kernel, name)
        function.restype, function.argtypes = result, arguments
    return kernel


def start(command, **options) -> tuple:
    """Popen > (process, group); group is None off Windows and when Windows did not let the command be grouped
    Keep the group and call close() once the command ended
    """
    if os.name != "nt":
        return subprocess.Popen(command, **options), None
    environment = {**(options.pop("env", None) or os.environ), INSIDE_VARIABLE: "1"}
    flags = options.pop("creationflags", 0)
    group = _create()
    if group is None:
        return subprocess.Popen(command, creationflags=flags, env=environment, **options), None
    # Suspended until it is a member: a child started before that would be outside
    process = subprocess.Popen(command, creationflags=flags | _CREATE_SUSPENDED, env=environment, **options)
    is_member = _assign(group, int(process._handle))
    if not _resume(process.pid):
        process.kill()
        process.wait()
        close(group)
        return subprocess.Popen(command, creationflags=flags, env=environment, **options), None
    if not is_member:
        close(group)
        return process, None
    return process, group


def _create() -> dict | None:
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("minimum_set", ctypes.c_size_t), ("maximum_set", ctypes.c_size_t), ("active", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = _kernel()
    name = f"projectops-job-{uuid.uuid4().hex}"
    handle = kernel.CreateJobObjectW(None, name)
    if not handle:
        return None
    # A program that asks to leave its job can still do so, instead of failing to start
    limits = Limits(flags=_BREAKAWAY_OK)
    kernel.SetInformationJobObject(handle, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
    return {"name": name, "handle": handle}


def _assign(group: dict, process_handle: int) -> bool:
    import ctypes

    kernel = _kernel()
    if not kernel.AssignProcessToJobObject(group["handle"], process_handle):
        return False
    held = ctypes.c_void_p()
    kernel.DuplicateHandle(kernel.GetCurrentProcess(), group["handle"], process_handle, ctypes.byref(held), 0, False,
                           _DUPLICATE_SAME_ACCESS)
    return True


def _resume(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    class Thread(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread", wintypes.DWORD),
                    ("owner", wintypes.DWORD), ("priority", wintypes.LONG), ("delta", wintypes.LONG),
                    ("flags", wintypes.DWORD)]

    kernel = _kernel()
    snapshot = kernel.CreateToolhelp32Snapshot(_SNAPSHOT_THREADS, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        return False
    is_resumed = False
    try:
        entry = Thread(size=ctypes.sizeof(Thread))
        more = kernel.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.owner == pid:
                thread = kernel.OpenThread(_THREAD_SUSPEND_RESUME, False, entry.thread)
                if thread:
                    is_resumed = kernel.ResumeThread(thread) != 0xFFFFFFFF or is_resumed
                    kernel.CloseHandle(thread)
            more = kernel.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return is_resumed


def close(group: dict | None) -> None:
    """Let go of the handle; members keep running"""
    if group:
        _kernel().CloseHandle(group["handle"])


def end(name: str) -> list | None:
    """End every member of the named job > the pids still in it; None when the job cannot be reached"""
    if os.name != "nt":
        return None
    kernel = _kernel()
    handle = kernel.OpenJobObjectW(_TERMINATE_AND_QUERY, False, name)
    if not handle:
        return None
    try:
        kernel.TerminateJobObject(handle, 1)
        deadline = time.monotonic() + END_WAIT_SECONDS
        left = _members(kernel, handle)
        while left and time.monotonic() < deadline:
            time.sleep(0.1)
            left = _members(kernel, handle)
        return left
    finally:
        kernel.CloseHandle(handle)


def _members(kernel, handle) -> list | None:
    import ctypes
    from ctypes import wintypes

    class Members(ctypes.Structure):
        _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD), ("pids", ctypes.c_size_t * _MAX_LISTED)]

    members = Members()
    if not kernel.QueryInformationJobObject(handle, _PROCESS_ID_LIST, ctypes.byref(members), ctypes.sizeof(members), None):
        return None
    return [members.pids[index] for index in range(members.listed)]
