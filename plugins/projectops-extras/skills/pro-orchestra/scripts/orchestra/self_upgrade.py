"""Watchers that live for days move to the newest installed release by themselves, so fixes reach them
The computer watcher and each run watcher look at every turn; a run watcher of a release that cannot do this is replaced
by the computer watcher. Only installed copies (a folder named after its version) switch, never a checkout
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import detached

CLI_IN_PLUGIN = Path("skills", "pro-orchestra", "scripts", "orchestra_cli.py")
# Folders above a file that are searched for the plugin manifest
MANIFEST_SEARCH_DEPTH = 6
RUN_WATCH_PATTERN = re.compile(r"^\s*(\d+)\s+.*?\s(\S+orchestra_cli\.py) wait --run-watch --run (\S+)")
# Windows command lines: a path with a space is quoted
WINDOWS_RUN_WATCH_PATTERN = re.compile(
    r'^(\d+)\t.*?\s(?:"([^"]+orchestra_cli\.py)"|(\S+orchestra_cli\.py)) wait --run-watch --run (\S+)')
# Windows has no `ps`: the command lines of the Python processes, as UTF-8
WINDOWS_PROCESS_QUERY = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                         "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
                         "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
WINDOWS_QUERY_TIMEOUT_SECONDS = 30
# Seconds a replaced run watcher may take to end
END_WAIT_SECONDS = 10
# A new release is tried with these before the watcher moves to it: the CLI imports every command module on the way
PROBE_ARGUMENTS = ("watch", "--help")
PROBE_TIMEOUT_SECONDS = 20


def plugin_version(code) -> Optional[tuple]:
    """(4, 200, 1) of the plugin that holds this file; None outside a plugin folder"""
    for folder in list(Path(code).parents)[:MANIFEST_SEARCH_DEPTH]:
        manifest = folder / ".claude-plugin" / "plugin.json"
        if manifest.is_file():
            try:
                return tuple(int(part) for part in json.loads(manifest.read_text(encoding="utf-8"))["version"].split("."))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return None
    return None


def version_text(code) -> str:
    found = plugin_version(code) if code else None
    return ".".join(map(str, found)) if found else "unknown"


def newest_cli(own: Path = detached.CLI_SCRIPT) -> Optional[Path]:
    """orchestra_cli.py of a higher version installed beside this one; None when there is none or this is no install"""
    own_version = plugin_version(own)
    plugin = own.parents[len(CLI_IN_PLUGIN.parts) - 1]
    if not own_version or plugin.name != version_text(own):
        return None
    found = []
    for folder in plugin.parent.iterdir():
        cli = folder / CLI_IN_PLUGIN
        version = plugin_version(cli) if cli.is_file() else None
        if version and version > own_version:
            found.append((version, cli))
    return max(found)[1] if found else None


def switch(arguments: list) -> Optional[int]:
    """Runs `arguments` with the newest release instead of this process. POSIX: the same process (never returns);
    Windows: the pid of the new one, and the caller ends. None when there is nothing newer, or it does not start:
    a half-copied or broken release is tried again at the next look
    """
    cli = newest_cli()
    if cli is None or not _starts(cli):
        return None
    command = [sys.executable, str(cli), *arguments]
    if os.name != "nt":
        sys.stdout.flush()
        os.execv(sys.executable, command)
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP).pid


def _starts(cli: Path) -> bool:
    """The release loads: a watcher that moved to one that cannot would be gone with nobody told"""
    try:
        return subprocess.run([sys.executable, str(cli), *PROBE_ARGUMENTS], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=PROBE_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_watchers() -> list:
    """[(pid, orchestra_cli.py path, run id)] of the detached run watchers of this computer"""
    if os.name == "nt":
        return _windows_run_watchers()
    try:
        listed = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, errors="replace",
                                timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [(int(found[1]), found[2], found[3]) for found in map(RUN_WATCH_PATTERN.match, listed.splitlines()) if found]


def _windows_run_watchers() -> list:
    try:
        listed = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_PROCESS_QUERY],
                                stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                                creationflags=subprocess.CREATE_NO_WINDOW,
                                timeout=WINDOWS_QUERY_TIMEOUT_SECONDS).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [(int(found[1]), found[2] or found[3], found[4])
            for found in map(WINDOWS_RUN_WATCH_PATTERN.match, listed.splitlines()) if found]


def end_older_run_watchers(run_id: str) -> int:
    """Ends the run's watchers of a lower version (their state is on disk) > how many ended"""
    own_version = plugin_version(detached.CLI_SCRIPT)
    older = [pid for pid, cli, watched in run_watchers()
             if watched == run_id and own_version and (plugin_version(cli) or own_version) < own_version]
    for pid in older:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            continue
        deadline = time.time() + END_WAIT_SECONDS
        while detached.process_start(pid) and time.time() < deadline:
            time.sleep(0.2)
    return len(older)
