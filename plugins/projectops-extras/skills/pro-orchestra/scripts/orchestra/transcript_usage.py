"""Lead usage from a Claude Code transcript (jsonl): turns, output tokens and cache reads
Streamed line by line; a line that is not usable is skipped. One message counts once, however many lines carry its id
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# Digits kept after the point in a mean per turn
MEAN_DECIMALS = 1


@dataclass(frozen=True)
class TranscriptUsage:
    turns: int
    output_tokens: int
    cache_read_tokens: int

    @property
    def output_per_turn(self) -> Optional[float]:
        return _mean(self.output_tokens, self.turns)

    @property
    def cache_read_per_turn(self) -> Optional[float]:
        return _mean(self.cache_read_tokens, self.turns)


def read_usage(path) -> TranscriptUsage:
    """Assistant turns of the main conversation (sub-agent lines are left out) with their summed tokens
    A message streamed over several lines counts once, with the largest value each field reached in any of them
    Raises OSError when the file cannot be opened or read
    """
    tokens_by_message_id: dict = {}
    tokens_without_message_id: list = []
    with open(Path(path).expanduser(), "r", encoding="utf-8", errors="replace") as transcript_file:
        for text_line in transcript_file:
            turn = _turn_of(text_line)
            if turn is None:
                continue
            message_id, output_tokens, cache_read_tokens = turn
            if message_id is None:
                tokens_without_message_id.append((output_tokens, cache_read_tokens))
                continue
            seen_output, seen_cache_read = tokens_by_message_id.get(message_id, (0, 0))
            tokens_by_message_id[message_id] = (max(seen_output, output_tokens), max(seen_cache_read, cache_read_tokens))
    all_turns = [*tokens_by_message_id.values(), *tokens_without_message_id]
    return TranscriptUsage(turns=len(all_turns), output_tokens=sum(output for output, _cache in all_turns),
                           cache_read_tokens=sum(cache for _output, cache in all_turns))


def _turn_of(text_line: str) -> Optional[tuple]:
    """(message id or None, output tokens, cache read tokens) of an assistant line with usage; None for any other line"""
    try:
        entry = json.loads(text_line)
    except ValueError:
        return None
    message = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(message, dict) or entry.get("isSidechain") is True:
        return None
    if (entry.get("type") or message.get("role")) != "assistant":
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    output_tokens = _token_count(usage.get("output_tokens"))
    cache_read_tokens = _token_count(usage.get("cache_read_input_tokens"))
    # A usage block without either figure says nothing about this turn
    if output_tokens is None and cache_read_tokens is None:
        return None
    message_id = message.get("id")
    return (message_id if isinstance(message_id, str) and message_id else None,
            output_tokens or 0, cache_read_tokens or 0)


def _token_count(value) -> Optional[int]:
    """A whole number of tokens, or None for anything else (text, bool, negative, inf, nan)"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return int(value) if value >= 0 else None


def _mean(total: int, turns: int) -> Optional[float]:
    return round(total / turns, MEAN_DECIMALS) if turns else None
