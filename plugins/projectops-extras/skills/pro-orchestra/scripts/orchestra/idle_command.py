"""Has the command running under a lock stopped using the processor? (`lock run`, asked at every renewal)"""
from __future__ import annotations

import os
import subprocess
import time
from typing import Optional

# Processor seconds the whole command tree must use within IDLE_COMMAND_SECONDS to count as working
ACTIVE_CPU_SECONDS = 5.0
IDLE_COMMAND_SECONDS = 600


def cpu_seconds_of(text: str) -> float:
    """ps time text ([days-][hours:]minutes:seconds) > seconds"""
    days, _, clock = text.rpartition("-")
    seconds = 0.0
    for part in clock.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds + int(days or 0) * 86400


def tree_cpu_seconds(root_pid: int) -> Optional[float]:
    """Processor time of a process and everything under it; None where it cannot be read (Windows, no ps)"""
    if os.name == "nt":
        return None
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,time="], capture_output=True, text=True, errors="replace", timeout=10,
                                env={**os.environ, "LC_ALL": "C"}).stdout
        rows = [(int(pid), int(parent), cpu_seconds_of(used)) for pid, parent, used in
                (line.split() for line in listed.splitlines())]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    tree = {root_pid}
    while True:
        grown = tree | {pid for pid, parent, _ in rows if parent in tree}
        if grown == tree:
            break
        tree = grown
    used_by_tree = [used for pid, _, used in rows if pid in tree]
    return sum(used_by_tree) if used_by_tree else None


class IdleWatch:
    """Seconds since the command tree last used the processor, from one reading per look"""

    def __init__(self):
        self._baseline: Optional[float] = None
        self._since = 0.0

    def idle_seconds(self, cpu_seconds: Optional[float], now: Optional[float] = None) -> float:
        now = time.monotonic() if now is None else now
        # An exited child takes its time out of the sum, so a drop is activity too
        if cpu_seconds is None or self._baseline is None or abs(cpu_seconds - self._baseline) >= ACTIVE_CPU_SECONDS:
            self._baseline, self._since = cpu_seconds, now
        return now - self._since
