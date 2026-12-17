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
    options = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
               else {"start_new_session": True})
    return subprocess.Popen([sys.executable, str(CLI_SCRIPT), *arguments], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options).pid


def process_start(pid: int) -> str | None:
    """Start time as `ps` prints it, so a reused pid is never taken for the process; None where `ps` cannot say"""
    try:
        answer = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                errors="replace", env={**os.environ, "LC_ALL": "C"}, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return answer.stdout.strip() or None
