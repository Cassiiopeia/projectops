"""Ledger commands of orchestra_cli: add, claim, heartbeat, report, verify, fail
Each runs against the current run (or --run) and returns the JSON payload; the ledger itself decides and refuses
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable, Optional, Union

from . import config, ledger, project, store, strings

# Next step to offer for each refusal code
REFUSAL_NEXT_STEPS = {
    "unknown_task": "orchestra_cli.py status",
    "unknown_kind": "use one of the kinds in details.kinds",
    "bad_title": "pass --title with a short description",
    "bad_scope": "pass --scope at least once, one path or folder inside the repo each (no absolute path, no ..; . is the whole repo)",
    "bad_dependencies": "pass --depends-on once per task id",
    "unknown_dependency": "orchestra_cli.py status (list the task ids), then pass existing ids to --depends-on",
    "already_claimed": "take another task, or wait for its owner to report",
    "not_claimable": "orchestra_cli.py status",
    "retries_exhausted": "ask the user how to go on (decisions), do not retry on your own",
    "dependencies_pending": "wait until those tasks are verified",
    "scope_overlap": "wait for the conflicting task, or claim again with --allow-overlap if sharing the files is fine",
    "bad_lease": f"pass --lease-minutes with a finite number above 0 and at most {ledger.MAX_LEASE_MINUTES}, "
                 "or leave it out for the default",
    "not_owner": "only the agent that claimed the task can do this; check --agent against orchestra_cli.py status",
    "not_active": "orchestra_cli.py status",
    "not_reported": "orchestra_cli.py status",
    "not_failable": "orchestra_cli.py status",
    "not_interruptible": "orchestra_cli.py status",
    "bad_resume": "use only transcript, worktree, diff_ref and checkpoint",
}
# fail > next step for each advice
FAIL_NEXT_STEPS = {
    ledger.ACTION_RETRY_SAME: "start a new worker for the same task on the same model",
    ledger.ACTION_RETRY_OTHER_MODEL: "start a new worker for the same task on another model (same tier or the next tier up)",
    ledger.ACTION_STOP_AND_ASK: "stop this task and ask the user (decisions) with the failure reasons",
}


@dataclass
class RunContext:
    """What every ledger command needs: language texts, project, the run folder"""
    texts: strings.Strings
    project_info: project.ProjectInfo
    run: Path
    run_id: str

    @cached_property
    def effective(self) -> config.Effective:
        return config.load(self.project_info)

    def retry_policy(self) -> ledger.RetryPolicy:
        return ledger.RetryPolicy(
            other_model_after_failures=self.effective.get("retry.other_model_after_failures"),
            stop_after_failures=self.effective.get("retry.stop_after_failures"))

    def lease_minutes(self, requested_minutes: Optional[float]) -> float:
        """--lease-minutes when given, else the lease_minutes setting"""
        return requested_minutes if requested_minutes is not None else self.effective.get("lease_minutes")


# Commands

def cmd_add(args) -> dict:
    """New task from flags: title, kind, scope paths, dependencies"""
    def execute(context: RunContext) -> dict:
        outcome = ledger.add(context.run, args.title, args.kind, args.scope or [], args.depends_on or [],
                             valid_kinds=context.effective.get("kinds", {}))
        return _task_answer(context, outcome, "ledger.added",
                            "orchestra_cli.py claim {task_id} --role <role> --agent-id <id> --runtime <runtime>")

    return _in_run(args, execute)


def cmd_claim(args) -> dict:
    """Worker takes a task (one winner when several claim at once); files and dependencies are checked"""
    def execute(context: RunContext) -> dict:
        outcome = ledger.claim(context.run, args.task_id, args.role, args.agent_id, args.runtime, args.profile,
                               args.model, context.lease_minutes(args.lease_minutes), args.allow_overlap,
                               context.retry_policy())
        return _task_answer(context, outcome, "ledger.claimed",
                            "work on it; orchestra_cli.py heartbeat {task_id} --agent <id> at each step, "
                            "then report {task_id} --summary <text> --agent <id>")

    return _in_run(args, execute)


def cmd_heartbeat(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = ledger.heartbeat(context.run, args.task_id, context.lease_minutes(args.lease_minutes), args.agent_id)
        return _task_answer(context, outcome, "ledger.heartbeat",
                            "orchestra_cli.py report {task_id} --summary <text> --agent <id> when done")

    return _in_run(args, execute)


def cmd_report(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = ledger.report(context.run, args.task_id, args.summary, args.path or [], args.agent_id)
        return _task_answer(context, outcome, "ledger.reported",
                            "lead: review it, then orchestra_cli.py verify {task_id} (or fail {task_id} --reason <text>)")

    return _in_run(args, execute)


def cmd_verify(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = ledger.verify(context.run, args.task_id)
        return _task_answer(context, outcome, "ledger.verified", "orchestra_cli.py status")

    return _in_run(args, execute)


def cmd_fail(args) -> dict:
    """Record a failed attempt and answer with the retry advice"""
    def execute(context: RunContext) -> dict:
        advice = ledger.fail(context.run, args.task_id, args.reason, context.retry_policy(), args.agent_id)
        if isinstance(advice, ledger.Refusal):
            return _refusal_answer(context, advice)
        action = advice["action"]
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "task_id": args.task_id, "status": ledger.STATUS_FAILED, "action": action,
                "attempts": advice["attempts"], "reason": advice["reason"], "failures": advice["failures"],
                "summary": context.texts.text(f"ledger.failed.{action}", task_id=args.task_id, attempts=advice["attempts"]),
                "next": FAIL_NEXT_STEPS[action]}

    return _in_run(args, execute)


# Answers

def _in_run(args, execute: Callable[[RunContext], dict]) -> dict:
    """Find the run (--run, else current) > run the command, or answer that there is no such run"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    run_id = args.run or store.current_run_id(project_info.key)
    if run_id is None:
        return {"ok": False, "code": "no_current_run", "project": project_info.key,
                "summary": texts.text("status.no_run", project=project_info.key),
                "next": 'orchestra_cli.py init --goal "<what this run should achieve>"'}
    run = _existing_run_folder(project_info.key, run_id)
    if run is None:
        return {"ok": False, "code": "unknown_run", "project": project_info.key, "run_id": run_id,
                "summary": texts.text("ledger.unknown_run", run_id=run_id, project=project_info.key),
                "next": "orchestra_cli.py status (shows the current run)"}
    return execute(RunContext(texts, project_info, run, run_id))


def _existing_run_folder(project_key: str, run_id: str) -> Optional[Path]:
    try:
        run = store.run_dir(project_key, run_id)
    except ValueError:
        return None
    return run if run.is_dir() else None


def _task_answer(context: RunContext, outcome: Union[ledger.Task, ledger.Refusal], summary_key: str,
                 next_step_template: str) -> dict:
    """The changed task with a summary; next_step_template may use {task_id}"""
    if isinstance(outcome, ledger.Refusal):
        return _refusal_answer(context, outcome)
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
            "task_id": outcome["id"], "status": outcome["status"], "task": outcome,
            "summary": context.texts.text(summary_key, **_text_params(outcome)),
            "next": next_step_template.format(task_id=outcome["id"])}


def _refusal_answer(context: RunContext, refusal: ledger.Refusal) -> dict:
    return {"ok": False, "code": refusal.code, "project": context.project_info.key, "run_id": context.run_id,
            "task_id": refusal.details.get("task_id"), "details": refusal.details,
            "summary": context.texts.text(f"ledger.refusal.{refusal.code}", **_text_params(refusal.details)),
            "next": REFUSAL_NEXT_STEPS.get(refusal.code)}


def _text_params(values: dict) -> dict:
    """Values for a summary template: lists joined, missing values shown as ?"""
    params = {}
    for key, value in values.items():
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(entry) for entry in value)
        params[key] = "?" if value is None else value
    # A task record calls its id "id"; the summary texts say task_id
    if "id" in values:
        params["task_id"] = values["id"]
    return params


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add the six ledger commands to the CLI parser (common holds --lang and --brief)"""
    run_option = argparse.ArgumentParser(add_help=False)
    run_option.add_argument("--run", help="run id (default: the current run)")
    lease_help = "how long the lease holds without a heartbeat (default: the lease_minutes setting)"
    # Caller check for the commands a worker sends after claiming (dest agent_id, like claim's --agent-id)
    agent_option = argparse.ArgumentParser(add_help=False)
    agent_option.add_argument("--agent", "--agent-id", dest="agent_id",
                              help="agent id the task was claimed with; another agent is refused (not_owner)")

    add = commands_parser.add_parser("add", parents=[common, run_option], help="add a task to the run")
    add.add_argument("--title", required=True, help="one line: what the task does")
    add.add_argument("--kind", required=True, help="task kind (decides the model tier), e.g. implement, design, review")
    add.add_argument("--scope", action="append",
                     help="path or folder the task touches, inside the repo (repeat for several; . is the whole repo)")
    add.add_argument("--depends-on", action="append", help="task id that must be verified first (repeat for several)")
    add.set_defaults(handler=cmd_add)

    claim = commands_parser.add_parser("claim", parents=[common, run_option], help="take a task as a worker")
    claim.add_argument("task_id")
    claim.add_argument("--role", required=True, help="role name of the worker")
    claim.add_argument("--agent-id", required=True, help="id of the worker's agent or session")
    claim.add_argument("--runtime", help="runtime that runs the worker (claude-code, paseo, ...)")
    claim.add_argument("--profile", help="account profile alias the worker runs on")
    claim.add_argument("--model", help="provider:model the worker runs")
    claim.add_argument("--lease-minutes", type=float, help=lease_help)
    claim.add_argument("--allow-overlap", action="store_true", help="claim even when files overlap a running task")
    claim.set_defaults(handler=cmd_claim)

    heartbeat = commands_parser.add_parser("heartbeat", parents=[common, run_option, agent_option],
                                           help="renew a task lease")
    heartbeat.add_argument("task_id")
    heartbeat.add_argument("--lease-minutes", type=float, help=lease_help)
    heartbeat.set_defaults(handler=cmd_heartbeat)

    report = commands_parser.add_parser("report", parents=[common, run_option, agent_option],
                                        help="hand in a task result")
    report.add_argument("task_id")
    report.add_argument("--summary", required=True, help="up to 10 lines on what was done")
    report.add_argument("--path", action="append", help="file the result is in (repeat for several)")
    report.set_defaults(handler=cmd_report)

    verify = commands_parser.add_parser("verify", parents=[common, run_option], help="accept a reported task (lead)")
    verify.add_argument("task_id")
    verify.set_defaults(handler=cmd_verify)

    fail = commands_parser.add_parser("fail", parents=[common, run_option, agent_option],
                                      help="record a failed attempt and get the retry advice")
    fail.add_argument("task_id")
    fail.add_argument("--reason", required=True, help="why the attempt failed")
    fail.set_defaults(handler=cmd_fail)
