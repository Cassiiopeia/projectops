"""PreToolUse hook for Claude Code and Codex (same stdin shape): blocks raw commands that create, delete or wipe virtual devices, or remove an installed app, and redirects (#954).
Codex runs it only where its hooks.json names this script (the user's own ~/.codex or the repo's .codex folder); Claude Code loads it from hooks.json

Blocked patterns are read from one place, the pro-launch device backend declarations (raw_command_patterns).
Commands without any related word pass without loading anything (runs on every Bash call, so it must be fast).
Bypass: commands containing PRO_LAUNCH_ALLOW_RAW=1 pass (when the user really wants it). Any error always passes.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

PLUGIN_ROOT = Path(os.environ.get("PLUGIN_ROOT") or os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parents[1])
LAUNCH_SCRIPTS = PLUGIN_ROOT / "skills" / "pro-launch" / "scripts"
# If none of these words appear, the patterns are not loaded
TRIGGER_WORDS = ("simctl", "avdmanager", "wipe-data", "emu kill", "emu  kill", "--uninstall-first", "install")
BYPASS_MARKER = "PRO_LAUNCH_ALLOW_RAW=1"
# Only inspect when the first word of an actually executed command is one of these tools (text searches like grep "simctl create" are not blocked)
DEVICE_TOOL_NAMES = ("xcrun", "simctl", "avdmanager", "emulator", "adb", "flutter")
# File extensions a tool may carry on Windows (flutter.bat · adb.exe · flutter.cmd)
TOOL_FILE_EXTENSIONS = (".exe", ".bat", ".cmd", ".ps1")
# Words that run the next word as a command
COMMAND_PREFIX_WORDS = ("sudo", "env", "exec", "time", "call", "start", "nohup", "command")
# Names of the shell tool in each agent: Claude Code Bash · Codex shell
SHELL_TOOL_NAMES = ("Bash", "shell", "local_shell", "exec_command")
_SEGMENT_SEPARATOR_PATTERN = re.compile(r"&&|\|\||[;|\n()]")
_ENV_ASSIGNMENT_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")


def _split_words(segment: str) -> list[str]:
    """Words of one command piece, quotes kept together: "C:\\Program Files\\adb.exe" install is two words (a path with spaces stays one)"""
    try:
        return shlex.split(segment, posix=os.name != "nt")
    except ValueError:   # an open quote: fall back to plain whitespace
        return segment.split()


def _tool_name(word: str) -> str:
    """adb · flutter from /usr/bin/adb · "C:\\Program Files\\flutter\\bin\\flutter.bat" (Windows paths are split on backslashes on any OS)"""
    path = word.strip("\"'")
    name = (PureWindowsPath(path) if "\\" in path else PurePosixPath(path)).name.lower()
    for extension in TOOL_FILE_EXTENSIONS:
        name = name.removesuffix(extension)
    return name


def device_tool_segments(command: str) -> list[str]:
    """Split the command on ; && || | and newlines, keeping only pieces whose first word (after env assignments and sudo) is a device tool."""
    segments = []
    for segment in _SEGMENT_SEPARATOR_PATTERN.split(command):
        words = _split_words(segment)
        while words and (_ENV_ASSIGNMENT_PATTERN.match(words[0]) or words[0] in COMMAND_PREFIX_WORDS):
            words.pop(0)
        if words and _tool_name(words[0]) in DEVICE_TOOL_NAMES:
            # The tool word is reduced to its name so the patterns (\badb\b ...) match a path with spaces too
            segments.append(" ".join([_tool_name(words[0]), *words[1:]]))
    return segments


def blocked_pattern(command: str):
    """One pattern to block > RawCommandPattern or None."""
    if BYPASS_MARKER in command or not any(word in command for word in TRIGGER_WORDS):
        return None
    for path in (str(PLUGIN_ROOT / "scripts"), str(LAUNCH_SCRIPTS)):
        if path not in sys.path:
            sys.path.insert(0, path)
    segments = device_tool_segments(command)
    if not segments:
        return None
    from pro_launch.runtime.device_backends import raw_command_patterns
    return next((pattern for pattern in raw_command_patterns() for segment in segments
                 if re.search(pattern.pattern, segment)), None)


def deny_response(command: str, pattern) -> dict:
    reason = (f"pro-launch: do not create, delete or wipe devices, or remove or downgrade an installed app, with raw commands; "
              f"several sessions share the devices on this machine and a store app must stay. Instead: {pattern.instead}  "
              f"(to borrow a device, use device acquire). "
              f"If the user explicitly wants the raw command, prefix it with {BYPASS_MARKER}.")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def _command_text(command) -> str:
    """Codex may send the command as a word list (["bash", "-lc", "adb install -d x.apk"]): the last item is the script"""
    if isinstance(command, list):
        return str(command[-1]) if command else ""
    return str(command or "")


def main(stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text or "{}")
        if payload.get("tool_name") not in SHELL_TOOL_NAMES:
            return 0
        command = _command_text((payload.get("tool_input") or {}).get("command"))
        pattern = blocked_pattern(command)
    except Exception:   # noqa: BLE001 — a hook error must not block the user's command
        return 0
    if pattern is not None:
        print(json.dumps(deny_response(command, pattern)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.stdin.buffer.read().decode("utf-8") if not sys.stdin.isatty() else ""))
