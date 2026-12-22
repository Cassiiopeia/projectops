"""Metrics command of orchestra_cli: figures of a run from its logged events (per kind, runtime and profile), or two runs side by side
Runs against the current run (or --run); metrics.py reads the events, nothing is changed
"""
from __future__ import annotations

import argparse
from typing import Optional

from . import metrics, metrics_tables
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser


def cmd_metrics(args) -> dict:
    """The run's figures; with --compare, the run next to another one"""
    def execute(context: RunContext) -> dict:
        project_key = context.project_info.key
        shown = metrics.summary(project_key, context.run_id, args.transcript)
        if args.compare is None:
            return _one_run_answer(context, shown)
        refusal = _compare_refusal(context, args.compare)
        if refusal:
            return refusal_answer(context, refusal)
        return _comparison_answer(context, shown, metrics.summary(project_key, args.compare))

    return in_run(args, execute)


def _compare_refusal(context: RunContext, compare_run_id: str) -> Optional[Refusal]:
    if compare_run_id == context.run_id:
        return Refusal("compare_same_run", {"run_id": compare_run_id})
    if not metrics.is_run_known(context.project_info.key, compare_run_id):
        return Refusal("unknown_compare_run", {"run_id": compare_run_id})
    return None


# Answers

def _one_run_answer(context: RunContext, figures: dict) -> dict:
    texts = context.texts
    # A figure that is not known (no transcript, or no turn to divide by) reads as - in the sentence
    run_figures = {name: _text_of(value) for name, value in metrics_tables.run_figures(figures).items()}
    lines = [texts.text("metrics.summary", run_id=context.run_id, **run_figures)]
    if figures["lead_turns"] is not None:
        lines.append(texts.text("metrics.lead_usage", **run_figures))
    tables = [metrics_tables.groups_table(texts, figures["groups"])] if figures["groups"] else []
    tables.append(metrics_tables.run_table(texts, figures))
    if figures["task_usage"]:
        tables.append(metrics_tables.task_usage_table(texts, figures["task_usage"]))
    flow_steps = [{key: event.get(key) for key in ("task", "step", "minutes", "lead_turns", "attempts")}
                  for event in metrics.read_events(context.project_info.key, context.run_id) if event.get("event") == "flow_step"]
    if flow_steps:
        lines.extend(texts.text("metrics.flow_step", **{key: _text_of(value) for key, value in row.items()}) for row in flow_steps)
    next_steps = ["orchestra_cli.py metrics --compare <run id> puts this run next to another one"]
    if figures["lead_turns"] is None:
        next_steps.append("--transcript <lead transcript .jsonl> adds the lead's turns and cache reads per turn")
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, **figures, "flow_steps": flow_steps,
              "table_markdown": "\n\n".join(tables), "summary": "\n".join(lines), "next": "; ".join(next_steps)}
    return _with_transcript_warnings(context, answer, [figures])


def _comparison_answer(context: RunContext, shown: dict, compared: dict) -> dict:
    texts = context.texts
    # A figure that is not known (no transcript) reads as - in the sentence
    shown_figures = {name: _text_of(value) for name, value in metrics_tables.run_figures(shown).items()}
    compared_figures = {f"compare_{name}": _text_of(value) for name, value in metrics_tables.run_figures(compared).items()}
    summary = texts.text("metrics.compare_summary", run_id=shown["run_id"], compare_run_id=compared["run_id"],
                         **shown_figures, **compared_figures)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": shown["run_id"],
              "compare_run_id": compared["run_id"], "current": shown, "compared": compared,
              "table_markdown": metrics_tables.comparison_table(texts, shown, compared), "summary": summary, "next": None}
    return _with_transcript_warnings(context, answer, [shown, compared])


def _text_of(value) -> object:
    return metrics_tables.EMPTY_CELL_TEXT if value is None else value


def _with_transcript_warnings(context: RunContext, answer: dict, summaries: list) -> dict:
    """A transcript that could not be read leaves the lead figures out: a warning, not a failure"""
    warnings = [context.texts.text("metrics.transcript_unreadable", transcript_path=figures["lead_transcript"],
                                   problem=figures["lead_transcript_problem"])
                for figures in summaries if figures["lead_transcript_problem"]]
    return {**answer, "warnings": warnings} if warnings else answer


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add metrics to the CLI parser (common holds --lang and --brief)"""
    metrics_parser = commands_parser.add_parser("metrics", parents=[common, run_option_parser()],
                                                help="figures of a run per kind, runtime and profile; --compare shows two runs side by side")
    metrics_parser.add_argument("--compare", metavar="RUN",
                                help="another run of this project to show next to this one (the current run, or --run)")
    metrics_parser.add_argument("--transcript",
                                help="the lead's Claude Code transcript (.jsonl) for turns and cache reads "
                                     "(default: the transcript the roster records for the lead); the --compare run always uses its roster's")
    metrics_parser.set_defaults(handler=cmd_metrics)
