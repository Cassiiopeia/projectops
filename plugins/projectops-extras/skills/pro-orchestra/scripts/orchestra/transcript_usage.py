"""Lead usage from a Claude Code, omp or pi transcript (jsonl): turns, output tokens, cache reads and Bash calls
Streamed line by line; a line that is not usable is skipped. One message counts once, however many lines carry its id
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .leases import parse_timestamp

# Digits kept after the point in a mean per turn
MEAN_DECIMALS = 1
# Tool name of a shell call in a tool_use block
BASH_TOOL_NAME = "Bash"


@dataclass(frozen=True)
class TranscriptUsage:
    turns: int
    output_tokens: int
    cache_read_tokens: int
    bash_calls: int

    @property
    def output_per_turn(self) -> Optional[float]:
        return _mean(self.output_tokens, self.turns)

    @property
    def cache_read_per_turn(self) -> Optional[float]:
        return _mean(self.cache_read_tokens, self.turns)


@dataclass
class _Message:
    """What every line of one message adds up to: the largest figure each field reached, the Bash calls seen"""
    output_tokens: int = 0
    cache_read_tokens: int = 0
    bash_call_ids: set = field(default_factory=set)
    # Bash calls whose block carries no id: the most any one line of the message showed
    bash_calls_without_id: int = 0

    def add_line(self, output_tokens: int, cache_read_tokens: int, bash_call_ids: list, bash_calls_without_id: int) -> None:
        self.output_tokens = max(self.output_tokens, output_tokens)
        self.cache_read_tokens = max(self.cache_read_tokens, cache_read_tokens)
        self.bash_call_ids.update(bash_call_ids)
        self.bash_calls_without_id = max(self.bash_calls_without_id, bash_calls_without_id)

    @property
    def bash_calls(self) -> int:
        return len(self.bash_call_ids) + self.bash_calls_without_id

    @property
    def is_turn(self) -> bool:
        """A message whose usage is all zero (an error notice, an empty stub) is not a turn"""
        return self.output_tokens > 0 or self.cache_read_tokens > 0


def read_usage(path, since: Optional[float] = None, until: Optional[float] = None) -> TranscriptUsage:
    """Assistant turns of the main conversation (sub-agent lines are left out) with their summed tokens and Bash calls
    since / until (epoch seconds): only lines written in that time
    A message streamed over several lines counts once, with the largest value each field reached in any of them
    Raises OSError when the file cannot be opened or read
    """
    messages_by_id: dict = {}
    messages_without_id: list = []
    with open(Path(path).expanduser(), "r", encoding="utf-8", errors="replace") as transcript_file:
        for text_line in transcript_file:
            line = _assistant_line_of(text_line)
            if line is None or not _is_written_between(text_line, since, until):
                continue
            message_id, figures = line
            if message_id is None:
                message = _Message()
                messages_without_id.append(message)
            else:
                message = messages_by_id.setdefault(message_id, _Message())
            message.add_line(*figures)
    messages = [*messages_by_id.values(), *messages_without_id]
    turns = [message for message in messages if message.is_turn]
    return TranscriptUsage(turns=len(turns), output_tokens=sum(message.output_tokens for message in turns),
                           cache_read_tokens=sum(message.cache_read_tokens for message in turns),
                           bash_calls=sum(message.bash_calls for message in messages))


def _is_written_between(text_line: str, since: Optional[float], until: Optional[float]) -> bool:
    """A line with no readable time is outside any asked span"""
    if since is None and until is None:
        return True
    moment = parse_timestamp(json.loads(text_line).get("timestamp"))
    if moment is None:
        return False
    return (since is None or moment.timestamp() >= since) and (until is None or moment.timestamp() <= until)


def _assistant_line_of(text_line: str) -> Optional[tuple]:
    """(message id or None, (output tokens, cache read tokens, Bash call ids, Bash calls without id)) of a main-thread assistant
    line that carries usage figures or Bash calls; None for any other line
    """
    try:
        entry = json.loads(text_line)
    except (ValueError, RecursionError):
        return None
    message = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(message, dict) or entry.get("isSidechain") is True:
        return None
    if entry.get("type") == "message":
        message = _claude_shaped_message(entry, message)
        entry = {"type": message.get("role")}
    if (entry.get("type") or message.get("role")) != "assistant":
        return None
    usage = message.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    output_tokens = _token_count(usage.get("output_tokens"))
    cache_read_tokens = _token_count(usage.get("cache_read_input_tokens"))
    bash_call_ids, bash_calls_without_id = _bash_calls_of(message.get("content"))
    # A line with neither a usage figure nor a Bash call says nothing about this turn
    if output_tokens is None and cache_read_tokens is None and not bash_call_ids and not bash_calls_without_id:
        return None
    message_id = message.get("id")
    return (message_id if isinstance(message_id, str) and message_id else None,
            (output_tokens or 0, cache_read_tokens or 0, bash_call_ids, bash_calls_without_id))


def _claude_shaped_message(entry: dict, message: dict) -> dict:
    """omp/pi message (usage.output, usage.cacheRead, toolCall blocks) in the Claude Code field names"""
    usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
    content = message.get("content") if isinstance(message.get("content"), list) else []
    calls = [{"type": "tool_use", "id": block.get("id"), "name": BASH_TOOL_NAME} for block in content
             if isinstance(block, dict) and block.get("type") == "toolCall" and block.get("name") == "bash"]
    return {"id": entry.get("id"), "role": message.get("role"), "content": calls,
            "usage": {"output_tokens": usage.get("output"), "cache_read_input_tokens": usage.get("cacheRead")}}


def _bash_calls_of(content) -> tuple:
    """(ids of the Bash tool_use blocks, how many of them carry no id) in one line's content"""
    blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
    bash_blocks = [block for block in blocks if block.get("type") == "tool_use" and block.get("name") == BASH_TOOL_NAME]
    ids = [block["id"] for block in bash_blocks if isinstance(block.get("id"), str) and block["id"]]
    return ids, len(bash_blocks) - len(ids)


def _token_count(value) -> Optional[int]:
    """A whole number of tokens, or None for anything else (text, bool, negative, inf, nan)"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return int(value) if value >= 0 else None


def _mean(total: int, turns: int) -> Optional[float]:
    return round(total / turns, MEAN_DECIMALS) if turns else None
