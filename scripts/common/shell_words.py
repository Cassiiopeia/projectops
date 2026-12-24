"""One shell word: the quoting of every command line a CLI hands out to be pasted (orchestra, pro-launch, init-worktree)"""
from __future__ import annotations

import os
import re
import shlex

# Drive-letter or UNC path: written with forward slashes, which Git Bash, cmd and PowerShell all read
_WINDOWS_PATH_PATTERN = re.compile(r"^([A-Za-z]:[\\/]|\\\\)")
# A word every shell reads as it is
_PLAIN_WORD_PATTERN = re.compile(r"[A-Za-z0-9_@%+=:,./-]+")
# Characters Git Bash still expands or eats inside double quotes
_EXPANDED_IN_DOUBLE_QUOTES = '$`"\\!'


def quoted(text: str) -> str:
    """One command-line word. Windows: commands run in Git Bash (some also in cmd), so never cmd-only quoting"""
    word = str(text)
    if os.name != "nt":
        return shlex.quote(word)
    if _WINDOWS_PATH_PATTERN.match(word):
        word = word.replace("\\", "/")
    if _PLAIN_WORD_PATTERN.fullmatch(word):
        return word
    # Double quotes also work in cmd; single quotes only where Git Bash would change the text
    if word and not any(character in word for character in _EXPANDED_IN_DOUBLE_QUOTES):
        return f'"{word}"'
    return shlex.quote(word)
