"""Reap command of orchestra_cli: which expired leases to check (plan), then act on what the runtimes answered (--observed)
Runs against the current run (or --run); reaper.py decides, nothing is called here: the lead makes the status and stop calls
"""
from __future__ import annotations

import argparse

from . import ledger, observations, orphans, reaper
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .text_input import add_text_source, text_or_file

# Written into next: how to hand the answers back
OBSERVED_EXAMPLE = '--observed \'{"<agent id>": "alive"}\' (alive or gone per agent; --observed-file <file> for a longer answer)'


def cmd_reap(args) -> dict:
    """No answers given: the plan. With --observed / --observed-file: act on them"""
    def execute(context: RunContext) -> dict:
        observed_text = text_or_file(args.observed, args.observed_file)
        if isinstance(observed_text, Refusal):
            return refusal_answer(context, observed_text)
        if observed_text is None:
            return _plan_answer(context)
        observed = observations.parse_observations(observed_text)
        if isinstance(observed, Refusal):
            return refusal_answer(context, observed)
        policy = reaper.ReapPolicy(orphans=context.effective.get("reap.orphans"),
                                   lease_minutes=context.lease_minutes(args.lease_minutes),
                                   retry_policy=context.retry_policy())
        results = reaper.apply(context.run, observed, policy)
        if isinstance(results, Refusal):
            return refusal_answer(context, results)
        return _applied_answer(context, results)

    return in_run(args, execute)


# Answers

def _plan_answer(context: RunContext) -> dict:
    texts = context.texts
    rows = []
    for check in reaper.plan(context.run):
        row = check.to_dict()
        if check.status_call is None:
            row["hint"] = texts.text("reap.no_runtime", agent_id=check.agent_id)
        rows.append(row)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "phase": "plan",
              "checks": rows}
    if not rows:
        return {**answer, "summary": texts.text("reap.nothing_expired"), "next": None}
    lines = [texts.text("reap.plan", count=len(rows))]
    lines += [texts.text("reap.plan_row", agent_id=row["agent_id"], runtime=row["runtime"] or "?",
                         task_ids=", ".join(row["task_ids"]) or "-") for row in rows]
    return {**answer, "summary": "\n".join(lines),
            "next": f"make each status_call (a row without one: look at the agent by hand), then run orchestra_cli.py reap {OBSERVED_EXAMPLE}"}


def _applied_answer(context: RunContext, results: list) -> dict:
    texts = context.texts
    # A row may stand for several (the capped skipped row carries a count)
    counts = {action: sum(row.get("count", 1) for row in results if row["action"] == action)
              for action in (reaper.ACTION_INTERRUPTED, reaper.ACTION_RENEWED, orphans.ACTION_ADOPTED,
                             orphans.ACTION_STOP_ORPHAN, orphans.ACTION_KEPT_ORPHAN, orphans.ACTION_ENDED_WITH_PARENT,
                             reaper.ACTION_SKIPPED)}
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "phase": "apply",
              "results": results, "counts": counts}
    warnings = [texts.text(f"reap.orphan_kept_{row['reason']}", agent_id=row["agent_id"], parent=row["parent"])
                for row in results if row["action"] == orphans.ACTION_KEPT_ORPHAN]
    if warnings:
        answer["warnings"] = warnings
    if not results:
        return {**answer, "summary": texts.text("reap.nothing_applied"), "next": None}
    return {**answer, "summary": texts.text("reap.applied", **counts), "next": _next_step_after(results, counts)}


def _next_step_after(results: list, counts: dict) -> str:
    steps = []
    interrupted = [row for row in results if row["action"] == reaper.ACTION_INTERRUPTED]
    stopped_ids = [row["task_id"] for row in interrupted if row["retry_action"] == ledger.ACTION_STOP_AND_ASK]
    if len(interrupted) > len(stopped_ids):
        steps.append("start a new worker for each other interrupted task (orchestra_cli.py dispatch <task>): its brief carries the resume record")
    if stopped_ids:
        steps.append(f"ask the user about {', '.join(stopped_ids)} (orchestra_cli.py decide add --task <id>): workers were lost "
                     "so often that the retry cap is reached, and the task is not claimable until the user decides")
    if counts[orphans.ACTION_STOP_ORPHAN]:
        steps.append("make the stop call of each stop_orphan row")
    return "; ".join(steps) or "orchestra_cli.py status"


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add reap to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    reap = commands_parser.add_parser("reap", parents=[common, run_option],
                                      help="expired leases: the status calls to make, then act on the answers")
    add_text_source(reap, "observed", 'what the status calls answered, JSON {"<agent id>": "alive" | "gone"}', is_required=False)
    reap.add_argument("--lease-minutes", type=float,
                      help="new lease of an agent found alive (default: the lease_minutes setting)")
    reap.set_defaults(handler=cmd_reap)
