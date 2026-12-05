"""Close command of orchestra_cli: end a run (run.json gets closed_at, the current pointer goes) and show its figures
Refused while tasks are claimed or running unless --force; the next steps (knowledge note, worktree clean-up) are text only
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Union

from . import ledger, metrics, metrics_tables, roster, store
from .leases import now_text
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

# run.json keys this command adds
CLOSED_AT_KEY = "closed_at"
FORCED_OPEN_TASKS_KEY = "closed_with_open_tasks"
# Columns of an open task in the answer
TASK_ROW_KEYS = ("id", "title", "status", "owner_role", "agent_id")


def cmd_close(args) -> dict:
    """Open tasks checked > run.json closed > current pointer cleared > close event logged > the run's figures"""
    def execute(context: RunContext) -> dict:
        closed_at = _closed_at_of(context.run)
        if closed_at:
            return refusal_answer(context, Refusal("run_already_closed", {"run_id": context.run_id, "closed_at": closed_at}))
        tasks = ledger.list_tasks(context.run)
        open_tasks = [task for task in tasks if task["status"] in ledger.ACTIVE_STATUSES]
        if open_tasks and not args.is_forced:
            return refusal_answer(context, Refusal("open_tasks", {"run_id": context.run_id, "task_ids": [task["id"] for task in open_tasks]}))
        closed = _mark_closed(context.run, [task["id"] for task in open_tasks])
        if isinstance(closed, Refusal):
            return refusal_answer(context, closed)
        is_current_cleared = store.clear_current(context.project_info.key, context.run_id)
        metrics.record_run_event(context.run, metrics.EVENT_CLOSE, None, open_tasks=len(open_tasks), is_forced=bool(open_tasks),
                                 tasks=len(tasks))
        return _closed_answer(context, closed, tasks, open_tasks, is_current_cleared, args.transcript)

    return in_run(args, execute)


def _closed_at_of(run: Path):
    return store.read_json_locked(run / store.RUN_FILE_NAME, {}).get(CLOSED_AT_KEY)


def _mark_closed(run: Path, forced_task_ids: list) -> Union[str, Refusal]:
    """closed_at into run.json under its lock (a second close that raced this one is refused); returns the time"""
    run_file = run / store.RUN_FILE_NAME
    with store.locked(run_file):
        run_meta = store.read_json(run_file, {})
        if run_meta.get(CLOSED_AT_KEY):
            return Refusal("run_already_closed", {"run_id": run.name, "closed_at": run_meta[CLOSED_AT_KEY]})
        run_meta[CLOSED_AT_KEY] = now_text()
        if forced_task_ids:
            run_meta[FORCED_OPEN_TASKS_KEY] = forced_task_ids
        store.write_json(run_file, run_meta)
        return run_meta[CLOSED_AT_KEY]


def _closed_answer(context: RunContext, closed_at: str, tasks: list, open_tasks: list, is_current_cleared: bool,
                   transcript_path) -> dict:
    texts = context.texts
    figures = metrics.summary(context.project_info.key, context.run_id, transcript_path)
    run_figures = metrics_tables.run_figures(figures)
    lines = [texts.text("close.closed", run_id=context.run_id, closed_at=closed_at),
             texts.text("metrics.summary", run_id=context.run_id, **run_figures)]
    if figures["lead_turns"] is not None:
        lines.append(texts.text("metrics.lead_usage", **run_figures))
    if open_tasks:
        lines.append(texts.text("close.forced", count=len(open_tasks), task_ids=", ".join(task["id"] for task in open_tasks)))
    unverified_ids = [task["id"] for task in tasks if task["status"] == ledger.STATUS_REPORTED]
    warnings = []
    if unverified_ids:
        warnings.append(texts.text("close.unverified", count=len(unverified_ids), task_ids=", ".join(unverified_ids)))
    if figures["lead_transcript_problem"]:
        warnings.append(texts.text("metrics.transcript_unreadable", transcript_path=figures["lead_transcript"],
                                   problem=figures["lead_transcript_problem"]))
    worktrees = _finished_task_worktrees(context.run, tasks)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "closed_at": closed_at,
              "is_current_cleared": is_current_cleared, "is_forced": bool(open_tasks),
              "open_tasks": [{key: task.get(key) for key in TASK_ROW_KEYS} for task in open_tasks], "worktrees": worktrees,
              "metrics": figures, "summary": "\n".join(lines), "next": _next_steps(context.run_id, worktrees)}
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
                       help="close although tasks are still claimed or running (they stay as they are)")
    close.add_argument("--transcript", help="the lead's transcript for the figures (default: the one recorded for the lead)")
    close.set_defaults(handler=cmd_close)
