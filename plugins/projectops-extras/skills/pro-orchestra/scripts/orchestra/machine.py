"""This machine: free memory in MB per OS (macOS vm_stat, Linux /proc/meminfo, Windows GlobalMemoryStatusEx)
None when the OS is not covered or the reading fails: a missing number never blocks work, it only skips the memory gate
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

BYTES_PER_MB = 1024 * 1024
KILOBYTES_PER_MB = 1024
# Seconds to wait for vm_stat before giving up
VM_STAT_TIMEOUT_SECONDS = 5
LINUX_MEMINFO_PATH = Path("/proc/meminfo")
# "Mach Virtual Memory Statistics: (page size of 16384 bytes)"
VM_STAT_PAGE_SIZE_PATTERN = re.compile(r"page size of (\d+) bytes")
VM_STAT_FREE_PAGES_PATTERN = re.compile(r"^Pages free:\s+(\d+)", re.MULTILINE)
VM_STAT_INACTIVE_PAGES_PATTERN = re.compile(r"^Pages inactive:\s+(\d+)", re.MULTILINE)
# "MemAvailable:    2048000 kB" (memory a new process can use without swapping)
MEMINFO_AVAILABLE_PATTERN = re.compile(r"^MemAvailable:\s+(\d+)\s*kB", re.MULTILINE)


class MemoryStatusEx(ctypes.Structure):
    """MEMORYSTATUSEX of the Win32 API (64 bytes; dwLength must be set to that size before the call)"""
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def free_memory_mb() -> Optional[int]:
    """Memory a new worker can use now, in whole MB; None when unknown"""
    try:
        if sys.platform == "darwin":
            return parse_vm_stat(_run_vm_stat())
        if sys.platform.startswith("linux"):
            return parse_meminfo(LINUX_MEMINFO_PATH.read_text(encoding="utf-8", errors="replace"))
        if sys.platform == "win32":
            return _free_memory_windows()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def load_per_core() -> Optional[float]:
    """One-minute load average divided by the cores; None where the OS has no load average"""
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (AttributeError, OSError):
        return None


def free_disk_gb(path) -> Optional[float]:
    try:
        return shutil.disk_usage(path).free / (BYTES_PER_MB * KILOBYTES_PER_MB)
    except OSError:
        return None


def parse_vm_stat(vm_stat_text: str) -> Optional[int]:
    """vm_stat output > (free + inactive pages) in MB; None when the page size or a page count is missing"""
    page_size = VM_STAT_PAGE_SIZE_PATTERN.search(vm_stat_text)
    free_pages = VM_STAT_FREE_PAGES_PATTERN.search(vm_stat_text)
    inactive_pages = VM_STAT_INACTIVE_PAGES_PATTERN.search(vm_stat_text)
    if not (page_size and free_pages and inactive_pages):
        return None
    pages = int(free_pages.group(1)) + int(inactive_pages.group(1))
    return pages * int(page_size.group(1)) // BYTES_PER_MB


def parse_meminfo(meminfo_text: str) -> Optional[int]:
    """/proc/meminfo > MemAvailable in MB; None when the line is missing"""
    available = MEMINFO_AVAILABLE_PATTERN.search(meminfo_text)
    return int(available.group(1)) // KILOBYTES_PER_MB if available else None


def _run_vm_stat() -> str:
    completed = subprocess.run(["vm_stat"], capture_output=True, encoding="utf-8", errors="replace",
                               timeout=VM_STAT_TIMEOUT_SECONDS)
    return completed.stdout or ""


def _free_memory_windows() -> Optional[int]:
    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    # ctypes.windll exists only on Windows
    call = ctypes.windll.kernel32.GlobalMemoryStatusEx
    call.argtypes = [ctypes.POINTER(MemoryStatusEx)]
    call.restype = ctypes.c_int
    if not call(ctypes.byref(status)):
        return None
    return int(status.ullAvailPhys // BYTES_PER_MB)
