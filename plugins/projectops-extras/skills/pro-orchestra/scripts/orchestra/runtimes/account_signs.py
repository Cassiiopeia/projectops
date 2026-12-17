"""How a process tells which CLI and which account folder it runs in"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

# provider > (environment variables that show this process runs in it, variable naming its folder, default folder)
SESSION_SIGNS = {
    "claude": (("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"), "CLAUDE_CONFIG_DIR", ".claude"),
    "codex": (("CODEX_SESSION_ID", "CODEX_THREAD_ID"), "CODEX_HOME", ".codex"),
}


def session_account() -> Optional[tuple]:
    """(provider, account folder) of this process, or None outside a known CLI"""
    for provider, (signs, folder_variable, default_folder) in SESSION_SIGNS.items():
        if any(os.environ.get(name) for name in signs):
            return provider, os.environ.get(folder_variable) or str(Path.home() / default_folder)
    return None
