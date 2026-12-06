"""One shell word: the only quoting the command lines orchestra hands out (brief, handover, wait) go through"""
from __future__ import annotations

import os
import shlex
import subprocess


def quoted(text: str) -> str:
    """One command-line word, quoted for this OS's shell (shlex on POSIX, list2cmdline on Windows)"""
    return subprocess.list2cmdline([str(text)]) if os.name == "nt" else shlex.quote(str(text))
