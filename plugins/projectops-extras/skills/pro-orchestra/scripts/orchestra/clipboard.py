"""Clipboard of this computer, for the one value that must not pass through the chat: a pairing link
None when no clipboard tool works (a server without a desktop): the caller offers standard input instead
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Optional

CLIPBOARD_TIMEOUT_SECONDS = 10
# Per OS, the first tool that works wins (an installed one may belong to another display server): (command that prints the clipboard, command that empties it: no input, or empty input)
# clip.exe leaves the old content when its input is empty, so Windows clears through .NET
WINDOWS_CLEAR = "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Clipboard]::Clear()"
WINDOWS_TOOLS = ((["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], ["powershell", "-NoProfile", "-STA", "-Command", WINDOWS_CLEAR]),)
MACOS_TOOLS = ((["pbpaste"], ["pbcopy"]),)
LINUX_TOOLS = ((["wl-paste", "--no-newline"], ["wl-copy"]),
               (["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard", "-i"]),
               (["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]),
               # Linux inside Windows: the clipboard is the one of Windows
               (["powershell.exe", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                ["powershell.exe", "-NoProfile", "-STA", "-Command", WINDOWS_CLEAR]))


def read() -> Optional[str]:
    return next((text for text in (_output_of(read_command) for read_command, _ in _tools()) if text is not None), None)


def clear() -> bool:
    """Empty the clipboard; False when something is still in it"""
    return any(_takes_nothing(clear_command) and not (_output_of(read_command) or "").strip() for read_command, clear_command in _tools())


def _tools() -> list:
    """The installed (read, clear) pairs of this OS"""
    if sys.platform == "darwin":
        candidates = MACOS_TOOLS
    else:
        candidates = WINDOWS_TOOLS if sys.platform.startswith("win") else LINUX_TOOLS
    return [pair for pair in candidates if all(shutil.which(command[0]) for command in pair)]


def _output_of(command: list) -> Optional[str]:
    """Output of the command, None when it failed (its error text is dropped: it could repeat the content)"""
    try:
        completed = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=CLIPBOARD_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (completed.stdout or "") if completed.returncode == 0 else None


def _takes_nothing(command: list) -> bool:
    """Run a clearing command with empty standard input. No pipes: the Linux tools leave a process behind that would hold them open"""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=CLIPBOARD_TIMEOUT_SECONDS, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
