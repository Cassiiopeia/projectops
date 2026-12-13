"""Read the Windows process list through the Win32 API, using only the standard library.

Starting PowerShell for a WMI query takes about a second and `web open` needs the list more than once.
A process whose command line cannot be read (protected, or another user's) is left out, as WMI leaves it empty.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

_SNAPSHOT_PROCESSES = 0x00000002
_QUERY_LIMITED_INFORMATION = 0x1000
_COMMAND_LINE_INFORMATION = 60          # NtQueryInformationProcess class, Windows 8.1 and later
_LENGTH_MISMATCH = 0xC0000004
_FILETIME_TICKS_PER_SECOND = 10_000_000
_FILETIME_UNIX_EPOCH = 116_444_736_000_000_000


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p)]


def _load_libraries():
    """Private library objects, so these signatures do not leak into other ctypes users."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    for function in (kernel32.Process32FirstW, kernel32.Process32NextW):
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    ntdll.NtQueryInformationProcess.restype = ctypes.c_long
    ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                                                ctypes.POINTER(wintypes.ULONG)]
    return kernel32, ntdll


def _command_line(ntdll, handle) -> str | None:
    needed = wintypes.ULONG(0)
    status = ntdll.NtQueryInformationProcess(handle, _COMMAND_LINE_INFORMATION, None, 0, ctypes.byref(needed))
    if status & 0xFFFFFFFF != _LENGTH_MISMATCH or not needed.value:
        return None
    buffer = ctypes.create_string_buffer(needed.value)
    if ntdll.NtQueryInformationProcess(handle, _COMMAND_LINE_INFORMATION, buffer, needed, ctypes.byref(needed)) < 0:
        return None
    text = _UnicodeString.from_buffer(buffer)
    if not text.Buffer or not text.Length:
        return None
    return ctypes.wstring_at(text.Buffer, text.Length // 2)


def _elapsed_seconds(kernel32, handle) -> int | None:
    created, exited, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
    if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                    ctypes.byref(kernel_time), ctypes.byref(user_time)):
        return None
    ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
    return int(time.time() - (ticks - _FILETIME_UNIX_EPOCH) / _FILETIME_TICKS_PER_SECOND)


def read_process_rows() -> list[dict] | None:
    """[{pid, ppid, elapsed_seconds, command}]. None if the API is unusable, so the caller can fall back."""
    if sys.platform != "win32":
        return None
    try:
        kernel32, ntdll = _load_libraries()
        snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
        if snapshot in (None, ctypes.c_void_p(-1).value):
            return None
        rows = []
        try:
            entry = _ProcessEntry(dwSize=ctypes.sizeof(_ProcessEntry))
            found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while found:
                handle = kernel32.OpenProcess(_QUERY_LIMITED_INFORMATION, False, entry.th32ProcessID)
                if handle:
                    try:
                        command = _command_line(ntdll, handle)
                        if command:
                            rows.append({"pid": entry.th32ProcessID, "ppid": entry.th32ParentProcessID,
                                         "command": command,
                                         "elapsed_seconds": _elapsed_seconds(kernel32, handle)})
                    finally:
                        kernel32.CloseHandle(handle)
                found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
        return rows or None
    except (OSError, AttributeError, ValueError):
        return None
