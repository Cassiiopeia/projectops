"""Worker brief: the fixed rules every worker gets (preamble), then the order and the skills that fit its kind
The preamble stays short: one line per rule, at most PREAMBLE_MAX_LINES lines
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import Effective

PREAMBLE_MAX_LINES = 15
# orchestra_cli.py sits one folder above this package
CLI_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "orchestra_cli.py"
# Task kind > skills the worker should use for it
SKILL_HINTS_BY_KIND = {
    "implement": (("pro-init-worktree", "work in your own worktree, never in the lead's folder"),),
    "verify": (("pro-launch", "devices, capture and servers"), ("pro-agent-test", "walk the app, web or server through")),
    "ops": (("pro-github", "issues, PRs, labels"), ("pro-commit", "commits"), ("pro-report", "the report")),
}
# Failure reasons of earlier attempts shown to a retrying worker (newest last)
FAILURES_SHOWN = 2
NO_FORBIDDEN_COMMANDS_TEXT = "none set by the project"


@dataclass(frozen=True)
class WorkerPlacement:
    """Where the worker runs, so its claim records it; checkpoint_dir is where long jobs save per-item results
    has_own_session: false for an in-process sub-agent, which shares the lead's session and so binds none
    """
    runtime: Optional[str] = None
    profile: Optional[str] = None
    model: Optional[str] = None
    checkpoint_dir: Optional[Path] = None
    has_own_session: bool = True


def cli_command() -> str:
    """Command prefix that runs orchestra_cli.py with the Python that runs this one (paths quoted: they may hold spaces)"""
    return f'"{sys.executable}" "{CLI_SCRIPT_PATH}"'


def build(task: dict, effective: Effective, run_id: str, role: str, placement: WorkerPlacement = WorkerPlacement()) -> str:
    """Preamble > blank line > the order (title, kind, scope, dependencies, earlier attempts) > skill hints"""
    sections = ["\n".join(preamble_lines(task, effective, run_id, role, placement)), "\n".join(_order_lines(task))]
    skills = _skill_lines(task["kind"])
    if skills:
        sections.append("\n".join(skills))
    return "\n\n".join(sections) + "\n"


def preamble_lines(task: dict, effective: Effective, run_id: str, role: str, placement: WorkerPlacement) -> list:
    task_id = task["id"]
    forbidden = effective.get("forbid")
    forbidden_text = " | ".join(str(entry) for entry in forbidden) if isinstance(forbidden, list) and forbidden \
        else NO_FORBIDDEN_COMMANDS_TEXT
    checkpoint_place = f"{placement.checkpoint_dir}/{task_id}/" if placement.checkpoint_dir \
        else f"checkpoints/{task_id}/ in the run folder"
    return [
        f"Orchestra run {run_id}: you are the {role}, your task is {task_id}. Run commands from inside this repo "
        f"(a worktree of it is fine). ORCH below stands for: {cli_command()}",
        f"1. First command, before anything else: ORCH claim {task_id} --run {run_id} --role {role} "
        f"--agent-id <your own agent id>{_session_flag(placement)}{_placement_flags(placement)} "
        "(ids: $PASEO_AGENT_ID and $CLAUDE_CODE_SESSION_ID when set, else the ids your runtime shows you)",
        f"2. At every step: ORCH heartbeat {task_id} --run {run_id} --agent <your agent id> (renews your lease).",
        f'3. When done: ORCH report {task_id} --run {run_id} --agent <your agent id> --summary "<up to 10 lines>" '
        f'--path <file> (one --path per file). If you cannot finish: ORCH fail {task_id} --run {run_id} '
        f'--agent <your agent id> --reason "<why>".',
        "4. Your reply is up to 10 lines plus file paths; anything larger goes into a file, never into the reply.",
        f"5. Touch only the task's scope: {', '.join(task['scope'])}. Start no separate agent session; in-process sub-agents are fine.",
        "6. Devices (emulator, simulator, browser) only through pro-launch leases.",
        f"7. Never run these commands: {forbidden_text}.",
        f"8. A job with several items or over about 10 minutes: save each item's result under {checkpoint_place} "
        "as you go, and resume from the last saved item if you are restarted.",
        "9. Messages go only to the lead, each with a kind: order (lead to you: answer with one report or one question), "
        "question (you to lead: one answer comes back), report and answer (nothing comes back).",
        '10. Never send an acknowledgement ("got it"); questions for the user go to decisions.md, not into chat.',
    ]


def _session_flag(placement: WorkerPlacement) -> str:
    return " --session <your own session id>" if placement.has_own_session else ""


def _placement_flags(placement: WorkerPlacement) -> str:
    flags = [f"--{name} {value}" for name, value in (("runtime", placement.runtime), ("profile", placement.profile),
                                                     ("model", placement.model)) if value]
    return "".join(f" {flag}" for flag in flags)


def _order_lines(task: dict) -> list:
    lines = [f"Order: {task['title']}", f"Kind: {task['kind']}. Scope: {', '.join(task['scope'])}."]
    if task.get("depends_on"):
        lines.append(f"Already verified: {', '.join(task['depends_on'])}.")
    lines += _resume_lines(task.get("resume"))
    failures = ((task.get("result") or {}).get("failures") or [])[-FAILURES_SHOWN:]
    lines += [f"Earlier attempt failed ({failure.get('time')}): {failure.get('reason')}" for failure in failures
              if isinstance(failure, dict)]
    return lines


def _resume_lines(resume) -> list:
    """A task taken over from a lost worker: where that worker left its work"""
    kept = {key: value for key, value in resume.items() if value} if isinstance(resume, dict) else {}
    if not kept:
        return []
    return ["Continue from the earlier worker, do not start over: "
            + ", ".join(f"{key} {value}" for key, value in kept.items()) + "."]


def _skill_lines(kind: str) -> list:
    hints = SKILL_HINTS_BY_KIND.get(kind, ())
    return ["Skills for this kind:"] + [f"- {skill}: {purpose}" for skill, purpose in hints] if hints else []
