"""Markdown tables and text parameters of the metrics command: tasks per kind/runtime/profile, run counters, two runs side by side"""
from __future__ import annotations

from typing import Optional

from .strings import Strings

# Run counters in table order, as paths into a metrics summary; the last segment names the figure (metrics.label.<name>)
RUN_FIGURE_PATHS = ("tasks", "totals.verified_tasks", "totals.wall_minutes", "totals.attempts", "totals.interruptions",
                    "totals.handoffs", "totals.refreshes", "totals.resumes", "totals.orphans_reaped", "totals.decisions_asked",
                    "lead_turns", "lead_bash_calls", "lead_output_per_turn", "lead_cache_read_per_turn")
# Longest cell text in a table
CELL_MAX_CHARACTERS = 60
EMPTY_CELL_TEXT = "-"


def run_figures(summary: dict) -> dict:
    """Figure name > value for the run counters of one summary (None where it is not known)"""
    return {path.rsplit(".", 1)[-1]: _value_at(summary, path) for path in RUN_FIGURE_PATHS}


def groups_table(texts: Strings, groups: list) -> str:
    """One row per kind/runtime/profile group"""
    headers = [texts.text("metrics.column.kind"), texts.text("metrics.column.runtime"), texts.text("metrics.column.profile"),
               texts.text("metrics.label.tasks"), texts.text("metrics.label.wall_minutes"),
               texts.text("metrics.label.attempts"), texts.text("metrics.label.interruptions")]
    return markdown_table(headers, [(group["kind"], group["runtime"], group["profile"], group["count"], group["wall_minutes"],
                                     group["attempts"], group["interruptions"]) for group in groups])


def task_usage_table(texts: Strings, rows: list) -> str:
    """One row per task whose worker transcript was read: output tokens and cache reads"""
    headers = [texts.text("metrics.column.task"), texts.text("metrics.column.kind"), texts.text("metrics.column.runtime"),
               texts.text("metrics.label.output_tokens"), texts.text("metrics.label.cache_read_tokens")]
    return markdown_table(headers, [(row["task"], row["kind"], row["runtime"], row["output_tokens"], row["cache_read_tokens"])
                                    for row in rows])


def run_table(texts: Strings, summary: dict) -> str:
    """Run counters of one run: figure, value"""
    return markdown_table([texts.text("metrics.column.metric"), summary["run_id"]],
                          [(texts.text(f"metrics.label.{name}"), value) for name, value in run_figures(summary).items()])


def comparison_table(texts: Strings, left: dict, right: dict) -> str:
    """Run counters of two runs side by side: figure, left run, right run"""
    right_figures = run_figures(right)
    return markdown_table([texts.text("metrics.column.metric"), left["run_id"], right["run_id"]],
                          [(texts.text(f"metrics.label.{name}"), value, right_figures[name])
                           for name, value in run_figures(left).items()])


def markdown_table(headers: list, rows: list) -> str:
    lines = ["| " + " | ".join(_cell(header) for header in headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(value) for value in row) + " |" for row in rows]
    return "\n".join(lines)


def _cell(value) -> str:
    """One cell: pipes and line breaks would split it, long text is cut, a missing value shows as -"""
    if value is None:
        return EMPTY_CELL_TEXT
    text = str(value).replace("|", "/").replace("\r", " ").replace("\n", " ")
    return text if len(text) <= CELL_MAX_CHARACTERS else text[:CELL_MAX_CHARACTERS - 3] + "..."


def _value_at(summary: dict, path: str) -> Optional[object]:
    node = summary
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node
