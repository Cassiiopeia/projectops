"""Per-task usage of the workers: output tokens and cache reads from each worker's transcript
A worker's transcript is the one its roster entry records, else the Claude Code transcript found by its session id; best effort
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import metrics_summary, roster, session_transcript, store, transcript_usage


def task_usage(run: Path, events: list) -> list:
    """One row per task with at least one readable worker transcript: task, kind, runtime, profile, agents read, turns, output and cache reads
    A task claimed by several agents (retries) adds up their transcripts; an agent without a transcript is left out
    """
    try:
        agents = roster.snapshot(run)["agents"]
    except (OSError, store.StoreError, store.LockTimeoutError):
        return []
    rows = []
    for task in metrics_summary.task_rows_of(events):
        usages = [(agent_id, _usage_of_agent(agents.get(agent_id))) for agent_id in task["agents"]]
        read = [(agent_id, usage) for agent_id, usage in usages if usage is not None]
        if read:
            rows.append({"task": task["task"], "kind": task["kind"], "runtime": task["runtime"], "profile": task["profile"],
                         "agents": [agent_id for agent_id, _usage in read], "turns": sum(usage.turns for _id, usage in read),
                         "output_tokens": sum(usage.output_tokens for _id, usage in read),
                         "cache_read_tokens": sum(usage.cache_read_tokens for _id, usage in read)})
    return rows


def _usage_of_agent(entry) -> Optional[transcript_usage.TranscriptUsage]:
    """Usage from the agent's transcript; None when none is recorded or found, or it cannot be read"""
    if not isinstance(entry, dict):
        return None
    transcript_path = entry.get("transcript") or session_transcript.find_transcript(entry.get("session_id"), entry.get("profile"))
    if not isinstance(transcript_path, str) or not transcript_path:
        return None
    try:
        return transcript_usage.read_usage(transcript_path)
    except (OSError, ValueError):
        return None
