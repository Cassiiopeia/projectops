"""Close command of orchestra_cli: end a run (run.json gets closed_at, the current pointer goes) and show its figures
Refused while tasks are claimed or running unless --force; the next steps (knowledge note, worktree clean-up) are text only
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Union

from .brief import one_line
from . import run_lookup, ledger, metrics, metrics_tables, notes, roster, seat, store
from .leases import now_text
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

# run.json key close adds when tasks were still open: their ids
FORCED_OPEN_TASKS_KEY = "closed_with_open_tasks"
# Columns of an open task in the answer
TASK_ROW_KEYS = ("id", "title", "status", "owner_role", "agent_id")


@dataclass
class _Closing:
    """What the locked step found: the run's end time, its tasks, the ones still open, and whether an earlier close marked it already"""
    closed_at: str
    tasks: list
    open_tasks: list = field(default_factory=list)
    is_already_closed: bool = False


def cmd_close(args) -> dict:
    """Open tasks checked and run.json closed (ledger locked) > close event > current pointer cleared > the run's figures
    A run closed earlier is not an error while its pointer is still current: closing again clears it (a close that stopped there)
    """
    def execute(context: RunContext) -> dict:
        with ledger.locked_tasks(context.run) as tasks:
            closing = _close_under_ledger_lock(context.run, tasks, args.is_forced)
        if isinstance(closing, Refusal):
            return refusal_answer(context, closing)
        if not closing.is_already_closed:
            metrics.record_run_event(context.run, metrics.EVENT_CLOSE, None, open_tasks=len(closing.open_tasks),
                                     is_forced=bool(closing.open_tasks), tasks=len(closing.tasks))
        try:
            is_current_cleared = store.clear_current(context.project_info.key, context.run_id)
            # Older code keeps finding a run: the pointer moves to another open run of the project
            others = run_lookup.open_runs(run_lookup.runs_of(context.project_info.key)) if is_current_cleared else []
            if others:
                store.set_current(context.project_info.key, others[0].run_id)
        except OSError as error:
            return refusal_answer(context, Refusal("current_not_cleared", {
                "run_id": context.run_id, "reason": error.strerror or type(error).__name__}))
        if closing.is_already_closed and not is_current_cleared:
            return refusal_answer(context, Refusal("run_already_closed", {"run_id": context.run_id, "closed_at": closing.closed_at}))
        return _closed_answer(context, closing, is_current_cleared, args.transcript)

    return in_run(args, execute)


def _close_under_ledger_lock(run: Path, tasks: list, is_forced: bool) -> Union[_Closing, Refusal]:
    """Already closed? > claimed or running tasks? > closed_at into run.json under its lock (ledger lock held by the caller)"""
    closed_at = store.closed_at_of(run)
    if closed_at:
        return _Closing(closed_at, tasks, is_already_closed=True)
    open_tasks = [task for task in tasks if task["status"] in ledger.HELD_STATUSES]
    if open_tasks and not is_forced:
        return Refusal("open_tasks", {"run_id": run.name, "task_ids": [task["id"] for task in open_tasks]})
    requests = notes.open_requests(run)
    if requests and not is_forced:
        listed = "; ".join(f"{note['id']} {one_line(note.get('text'), notes.REQUEST_LINE_MAX_CHARACTERS)}" for note in requests)
        return Refusal("open_requests", {"run_id": run.name, "requests": listed})
    run_file = run / store.RUN_FILE_NAME
    with store.locked(run_file):
        run_meta = store.read_json(run_file, {})
        run_meta[store.CLOSED_AT_KEY] = now_text()
        if open_tasks:
            run_meta[FORCED_OPEN_TASKS_KEY] = [task["id"] for task in open_tasks]
        store.write_json(run_file, run_meta)
    return _Closing(run_meta[store.CLOSED_AT_KEY], tasks, open_tasks)


def _closed_answer(context: RunContext, closing: _Closing, is_current_cleared: bool, transcript_path) -> dict:
    texts = context.texts
    figures = metrics.summary(context.project_info.key, context.run_id, transcript_path)
    run_figures = metrics_tables.run_figures(figures)
    lines = [texts.text("close.already_closed" if closing.is_already_closed else "close.closed",
                        run_id=context.run_id, closed_at=closing.closed_at),
             texts.text("metrics.summary", run_id=context.run_id, **run_figures)]
    if is_current_cleared and closing.is_already_closed:
        lines.append(texts.text("close.pointer_cleared"))
    if figures["lead_turns"] is not None:
        lines.append(texts.text("metrics.lead_usage", **run_figures))
    if closing.open_tasks:
        lines.append(texts.text("close.forced", count=len(closing.open_tasks),
                                task_ids=", ".join(task["id"] for task in closing.open_tasks)))
    unverified_ids = [task["id"] for task in closing.tasks if task["status"] == ledger.STATUS_REPORTED]
    warnings = []
    if unverified_ids:
        warnings.append(texts.text("close.unverified", count=len(unverified_ids), task_ids=", ".join(unverified_ids)))
    if figures["lead_transcript_problem"]:
        warnings.append(texts.text("metrics.transcript_unreadable", transcript_path=figures["lead_transcript"],
                                   problem=figures["lead_transcript_problem"]))
    open_requests = notes.open_requests(context.run)
    if open_requests:
        warnings.append(texts.text("close.open_requests", count=len(open_requests),
                                   note_ids=", ".join(note["id"] for note in open_requests)))
    worktrees = _finished_task_worktrees(context.run, closing.tasks)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
              "closed_at": closing.closed_at, "is_already_closed": closing.is_already_closed,
              "is_current_cleared": is_current_cleared, "is_forced": bool(closing.open_tasks),
              "open_tasks": [{key: task.get(key) for key in TASK_ROW_KEYS} for task in closing.open_tasks],
              "worktrees": worktrees, "metrics": figures, "summary": "\n".join(lines),
              "next": _next_steps(context.run_id, worktrees)}
    if warnings:
        answer["warnings"] = warnings
    return answer


def _finished_task_worktrees(run: Path, tasks: list) -> list:
    """Worktree folders the roster recorded for agents that owned a verified task (each once)"""
    owner_ids = {task.get("agent_id") for task in tasks if task["status"] == ledger.STATUS_VERIFIED}
    agents = roster.snapshot(run)["agents"]
    folders = [agents[agent_id].get("worktree") for agent_id in agents if agent_id in owner_ids]
    return list(dict.fromkeys(folder for folder in folders if isinstance(folder, str) and folder))


def _next_steps(run_id: str, worktrees: list) -> str:
    steps = [f"/pro-brain writes the knowledge note for run {run_id}",
             f"orchestra_cli.py metrics --run {run_id} shows the figures again"]
    cleanup = "remove the worktrees of finished tasks once their issues are closed (pro-disk-cleanup checks that; nothing was deleted here)"
    steps.append(f"{cleanup}: {', '.join(worktrees)}" if worktrees else cleanup)
    return "; ".join(steps)


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add close to the CLI parser (common holds --lang and --brief)"""
    close = commands_parser.add_parser("close", parents=[common, run_option_parser()],
                                       help="end the run: closed_at, current pointer cleared, figures, next steps")
    close.add_argument("--force", dest="is_forced", action="store_true",
                       help="close although tasks are still claimed or running or user requests are open")
    close.add_argument("--transcript", help="the lead's transcript for the figures (default: the one recorded for the lead)")
    close.set_defaults(handler=cmd_close, lead_only=seat.always)
