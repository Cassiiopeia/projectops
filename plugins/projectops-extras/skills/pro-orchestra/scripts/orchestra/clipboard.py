"""Clipboard of this computer, for the one value that must not pass through the chat: a pairing link
None when there is no clipboard tool (a server without a desktop): the caller offers standard input instead
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Optional

CLIPBOARD_TIMEOUT_SECONDS = 10
# Per OS, first installed tool wins: (command that prints the clipboard, command that replaces it with its standard input)
WINDOWS_TOOLS = ((["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], ["clip"]),)
MACOS_TOOLS = ((["pbpaste"], ["pbcopy"]),)
LINUX_TOOLS = ((["wl-paste", "--no-newline"], ["wl-copy"]),
               (["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard", "-i"]),
               (["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]))


def read() -> Optional[str]:
    tools = _tools()
    return _run(tools[0]) if tools else None


def clear() -> bool:
    """Replace the content with nothing; False when that did not work"""
    tools = _tools()
    return tools is not None and _run(tools[1], "") is not None


def _tools() -> Optional[tuple]:
    if sys.platform == "darwin":
        candidates = MACOS_TOOLS
    else:
        candidates = WINDOWS_TOOLS if sys.platform.startswith("win") else LINUX_TOOLS
    return next((pair for pair in candidates if all(shutil.which(command[0]) for command in pair)), None)


def _run(command: list, text: Optional[str] = None) -> Optional[str]:
    """Output of the command, None when it failed (its error text is dropped: it could repeat the content)"""
    try:
        completed = subprocess.run(command, input=text or "", capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=CLIPBOARD_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (completed.stdout or "") if completed.returncode == 0 else None
