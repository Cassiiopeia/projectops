"""Metrics: one jsonl line per run event in log/orchestra/<project>/metrics.jsonl, and the per-run summary read back from it
Writes are best-effort and take no ledger or roster lock: callers write after their own lock is released, one append per line
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import metrics_summary, metrics_workers, roster, session_transcript, store, transcript_usage
from .brief import one_line
from .defaults import LEAD_ROLE_NAME
from .leases import now_text
from .metrics_summary import (EVENT_CLAIM, EVENT_CLOSE, EVENT_DECISION_ASKED, EVENT_FAIL,  # noqa: F401 - the names callers record under
                              EVENT_HANDOFF, EVENT_INTERRUPTED, EVENT_REAPED, EVENT_REFRESH, EVENT_REPORT, EVENT_RESUME,
                              EVENT_VERIFY)
from .projectops_paths import log_dir, prepare_log_dir

LOG_FILE_NAME = "metrics.jsonl"
# Longest text value kept in a line (a longer one is cut, so a line stays small enough for one append)
VALUE_MAX_CHARACTERS = 200
# Longest problem text returned from a failed write
PROBLEM_MAX_CHARACTERS = 200


# Writing

def record(project_key: str, event: dict) -> Optional[str]:
    """Add one line to the project's metrics.jsonl (time is added when the event has none)
    Best effort: the problem text comes back when the line could not be written; nothing is raised
    """
    try:
        if not store.PLAIN_FOLDER_NAME_PATTERN.fullmatch(project_key):
            return "the project key is not a plain folder name"
        line = {"time": now_text(), **{key: _short(value) for key, value in event.items()}}
        encoded = (json.dumps(line, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        folder = prepare_log_dir(store.SKILL_FOLDER_NAME) / project_key
        folder.mkdir(parents=True, exist_ok=True)
        # One unbuffered write in append mode: lines of several processes never mix
        with open(folder / LOG_FILE_NAME, "ab", buffering=0) as log_file:
            log_file.write(encoded)
    except Exception as error:  # a metric is never worth failing the command that caused it
        return one_line(str(error) or type(error).__name__, PROBLEM_MAX_CHARACTERS)
    return None


def record_run_event(run: Path, event_name: str, task: Optional[dict] = None, **fields) -> Optional[str]:
    """record() for a run folder: run id and project key come from the folder, the task gives id, kind, runtime, profile, model, agent
    fields (attempts, counts, trigger, ...) are added as they are; best effort like record
    """
    try:
        run = Path(run)
        task = task or {}
        event = {"run": run.name, "event": event_name, "task": task.get("id"), "kind": task.get("kind"),
                 "runtime": task.get("runtime"), "profile": task.get("profile"), "model": task.get("model")}
        if task.get("agent_id"):
            event["agent"] = task["agent_id"]
        return record(store.project_key_of(run), {**event, **fields})
    except Exception as error:  # same promise as record: no metric failure reaches the caller
        return one_line(str(error) or type(error).__name__, PROBLEM_MAX_CHARACTERS)


def _short(value):
    return one_line(value, VALUE_MAX_CHARACTERS) if isinstance(value, str) else value


# Reading

def read_events(project_key: str, run_id: str) -> list:
    """Events of one run, in the order they were logged; lines that are not JSON objects are skipped"""
    events: list = []
    try:
        with open(log_dir(store.SKILL_FOLDER_NAME) / project_key / LOG_FILE_NAME, "r", encoding="utf-8", errors="replace") as log_file:
            for text_line in log_file:
                event = _event_of(text_line)
                if event is not None and event.get("run") == run_id:
                    events.append(event)
    except FileNotFoundError:
        pass
    return events


def _event_of(text_line: str) -> Optional[dict]:
    try:
        event = json.loads(text_line)
    except (ValueError, RecursionError):
        return None
    return event if isinstance(event, dict) else None


# Summary

def summary(project_key: str, run_id: str, transcript_path: Optional[str] = None) -> dict:
    """The run's figures: event_count, tasks, groups, totals (metrics_summary), task_usage (the workers' transcripts)
    and the lead's usage from its transcript (the lead_* keys stay None without one)
    transcript_path: given by the caller, else the one the roster records for the lead, else the Claude Code transcript of its session
    """
    events = read_events(project_key, run_id)
    run = _existing_run_folder(project_key, run_id)
    figures = {"run_id": run_id, **metrics_summary.summarize(events), "task_usage": metrics_workers.task_usage(run, events) if run else []}
    # tasks: every task in the run's ledger, claimed or not (events alone miss unclaimed ones)
    ledger_file = run / store.LEDGER_FILE_NAME if run else None
    if ledger_file and ledger_file.is_file():
        figures["tasks"] = len(store.read_json(ledger_file, {}).get("tasks", []))
    return {**figures, **_lead_figures(transcript_path or _lead_transcript_path(run))}


def _lead_figures(transcript_path: Optional[str]) -> dict:
    figures = {"lead_turns": None, "lead_output_tokens": None, "lead_output_per_turn": None, "lead_cache_read_tokens": None,
               "lead_cache_read_per_turn": None, "lead_bash_calls": None, "lead_transcript": transcript_path,
               "lead_transcript_problem": None}
    if not transcript_path:
        return figures
    try:
        usage = transcript_usage.read_usage(transcript_path)
    except (OSError, ValueError) as error:
        return {**figures, "lead_transcript_problem": getattr(error, "strerror", None) or type(error).__name__}
    return {**figures, "lead_turns": usage.turns, "lead_output_tokens": usage.output_tokens,
            "lead_output_per_turn": usage.output_per_turn, "lead_cache_read_tokens": usage.cache_read_tokens,
            "lead_cache_read_per_turn": usage.cache_read_per_turn, "lead_bash_calls": usage.bash_calls}


def _lead_transcript_path(run: Optional[Path]) -> Optional[str]:
    """The lead's transcript: the roster's record, else the Claude Code file of its session id when that file exists
    None when the run folder is gone, the lead is unknown or no transcript is found
    """
    try:
        lead = roster.who(run, LEAD_ROLE_NAME) if run else None
    except (OSError, store.StoreError, store.LockTimeoutError):
        return None
    if lead is None:
        return None
    return lead.transcript or session_transcript.find_transcript(lead.session_id, lead.profile)


def _existing_run_folder(project_key: str, run_id: str) -> Optional[Path]:
    try:
        run = store.run_dir(project_key, run_id)
    except ValueError:
        return None
    return run if run.is_dir() else None


def is_run_known(project_key: str, run_id: str) -> bool:
    """The run has a folder, or events in the log (a cleaned-up run keeps its metrics)"""
    return _existing_run_folder(project_key, run_id) is not None or bool(read_events(project_key, run_id))
