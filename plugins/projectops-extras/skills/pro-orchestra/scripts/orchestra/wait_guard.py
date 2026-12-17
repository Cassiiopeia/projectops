"""What the seated lead may not run in the foreground: waiting, builds, test suites, deploys

Pure text rules; the list of blocking calls is data (runtimes/blocking_calls.json). A command is judged by the words at
the start of each shell segment, so the same words inside quotes, a heredoc or a search pattern do not count.
An unknown slow command is not guessed at: the hook sees it only after it ran.
"""
from __future__ import annotations

import json
import re
import shlex
from functools import lru_cache
from pathlib import Path

RULES_FILE = Path(__file__).resolve().parent / "runtimes" / "blocking_calls.json"
SHELL_TOOL = "Bash"
# Put in front of a command to run it in the foreground anyway
ESCAPE_MARK = "ORCHESTRA_WAIT_OK=1"
WAIT_COMMAND = "python3 ~/.projectops/bin/projectops_cli.py orchestra wait --for"
SLEEP_PATTERN = re.compile(r"sleep\s+(\d+(?:\.\d+)?)([smh]?)")
SLEEP_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600}
LOOP_PATTERN = re.compile(r"(while|until|for)\s")
# Words before the real command of a segment
PREFIX_PATTERN = re.compile(r"(?:(?:\w+=\S*|time|nohup|env(?:\s+-u\s+\S+)*|do|then|else|timeout\s+\S+)\s+)+")
HEREDOC_PATTERN = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)
QUOTED_PATTERN = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", re.S)


@lru_cache(maxsize=1)
def _rules() -> tuple:
    """(command rules, tool name > tool rule) over every runtime's list"""
    groups = [group for group in json.loads(RULES_FILE.read_text(encoding="utf-8")).values() if isinstance(group, dict)]
    commands = [rule for group in groups for rule in group.get("commands", [])]
    tools = {rule["name"]: rule for group in groups for rule in group.get("tools", [])}
    return commands, tools


def _segments(command: str) -> list:
    """Shell segments without heredoc bodies, quoted text and anything sent to the background with &"""
    bare = QUOTED_PATTERN.sub("Q", HEREDOC_PATTERN.sub(" ", command))
    parts = re.split(r"(&&|\|\||;|\||\n|\(|\)|(?<![>&\d])&(?![>&\d]))", bare)
    kept = []
    for index in range(0, len(parts), 2):
        if index + 1 < len(parts) and parts[index + 1] == "&":
            continue
        segment = parts[index].strip()
        prefix = PREFIX_PATTERN.match(segment)
        segment = segment[prefix.end():] if prefix else segment
        if segment:
            kept.append(segment)
    return kept


def command_reason(command: str, foreground_seconds: float) -> str | None:
    """Why this foreground shell command would keep the lead busy, or None"""
    segments = _segments(command)
    is_loop = any(LOOP_PATTERN.match(segment) for segment in segments)
    for segment in segments:
        sleep = SLEEP_PATTERN.match(segment)
        if sleep and (is_loop or float(sleep.group(1)) * SLEEP_UNITS[sleep.group(2)] > foreground_seconds):
            return "sleeps in a loop" if is_loop else "sleeps"
        for rule in _rules()[0]:
            if re.match(rule["pattern"], segment) and not (rule.get("unless") and re.search(rule["unless"], segment)):
                return rule["why"]
    return None


def _is_bounded(tool_input: dict, foreground_seconds: float) -> bool:
    """The call's own timeout (milliseconds) ends it soon enough"""
    timeout = tool_input.get("timeout")
    return isinstance(timeout, (int, float)) and 0 < timeout <= foreground_seconds * 1000


def refusal(tool_name: str, tool_input: dict, foreground_seconds: float) -> str | None:
    """Text refusing this tool call for the lead, with the form that works, or None"""
    head = "you are the lead and the user must always reach you: "
    if tool_name == SHELL_TOOL:
        command = str(tool_input.get("command") or "")
        if tool_input.get("run_in_background") is True or ESCAPE_MARK in command:
            return None
        why = command_reason(command, foreground_seconds)
        if why is None or _is_bounded(tool_input, foreground_seconds):
            return None
        return (f"{head}this command {why}. Run it as a job that wakes you: {WAIT_COMMAND} {shlex.quote(command)}"
                f"  (or set run_in_background: true). If it really ends at once, put {ESCAPE_MARK} in front")
    rule = _rules()[1].get(tool_name)
    if rule is None:
        return None
    value = tool_input.get(rule.get("key"))
    if "only_value" in rule and value is not rule["only_value"]:
        return None
    if "pass_value" in rule and (value is rule["pass_value"] or _is_bounded(tool_input, foreground_seconds)):
        return None
    return f"{head}this call {rule['why']}: {rule['instead']}"


def may_block(tool_name: str, tool_input: dict) -> bool:
    """Cheap pre-check before the run and config are looked up: would any threshold refuse this call"""
    return refusal(tool_name, tool_input, 0) is not None
