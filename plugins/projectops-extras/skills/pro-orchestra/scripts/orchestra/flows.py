"""Flows: a task and its follow-up steps as linked tasks. A step with a command needs no worker: the CLI runs it as a job
that starts the next command step by itself and wakes the lead only when a step fails or when there is work for an agent
Commands come from the user's own settings only and are stored on the task when it is added
"""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Optional, Union

from . import ledger, metrics, roster, stops, store, transcript_usage
from .refusal import Refusal

NO_FLOW = "none"
APP_PROJECT = "app"
OTHER_PROJECT = "other"
# Step name > task kind; a step the user names that is not here runs as ops
STEP_KINDS = {"e2e": "verify"}
DEFAULT_STEP_KIND = "ops"
# A store build takes about half an hour: the "still running" message must not arrive before it can have ended
COMMAND_STILL_RUNNING_MINUTES = 90
ISSUE_PLACEHOLDER = "{issue}"
# Files that mark a store app, at the repo root or one folder below
APP_MARKERS = ("pubspec.yaml", "*/pubspec.yaml")
_ISSUE_NUMBER = re.compile(r"#(\d+)$")


def project_type(root: Path) -> str:
    return APP_PROJECT if any(next(root.glob(pattern), None) for pattern in APP_MARKERS) else OTHER_PROJECT


def chosen(effective, root: Path, asked: Optional[str], kind: str) -> Optional[str]:
    """--flow wins; without it an implement task takes the flow set for this type of project"""
    if asked:
        return None if asked == NO_FLOW else asked
    by_type = effective.get("flow")
    name = by_type.get(project_type(root)) if kind == "implement" and isinstance(by_type, dict) else None
    return None if name in (None, NO_FLOW) else name


def plan(effective, name: str, issue: Optional[str]) -> Union[list, Refusal]:
    """[{step, kind, command}] of a flow, checked before any task is added"""
    flows = effective.get("flows") or {}
    steps = flows.get(name)
    if not isinstance(steps, list) or not steps or not all(isinstance(step, str) and step.strip() for step in steps):
        return Refusal("unknown_flow", {"flow": name, "flows": sorted(flows)})
    commands = effective.get("flow_commands") or {}
    matched = _ISSUE_NUMBER.search(issue or "")
    planned = []
    for step in steps:
        command = commands.get(step)
        if command and ISSUE_PLACEHOLDER in command:
            if not matched:
                return Refusal("flow_needs_issue", {"flow": name, "step": step})
            command = command.replace(ISSUE_PLACEHOLDER, matched.group(1))
        planned.append({"step": step, "kind": STEP_KINDS.get(step, DEFAULT_STEP_KIND), "command": command})
    return planned


def add(run: Path, first: ledger.Task, planned: list, issue: Optional[str], kinds,
        more_issues: Optional[list] = None) -> Union[list, Refusal]:
    """The follow-up tasks, each depending on the one before; only the last one needs the proof on the issue"""
    number = _ISSUE_NUMBER.search(issue or "")
    suffix = f" (#{number.group(1)})" if number else ""
    previous, added = first["id"], []
    for index, step in enumerate(planned):
        work = {"step": step["step"], "command": step["command"],
                "issue": issue if index == len(planned) - 1 else None,
                "more_issues": more_issues if index == len(planned) - 1 else None}
        # A step edits no file of its own: a path only this step has, so it never blocks another task's files
        scope = [f".git/flow/{first['id']}/{step['step']}"]
        outcome = ledger.add(run, f"{step['step']}: {first['title']}{suffix}", step["kind"], scope, [previous],
                             valid_kinds=kinds, work=work)
        if isinstance(outcome, Refusal):
            return outcome
        added.append(outcome)
        previous = outcome["id"]
    return added


def ready_commands(run: Path) -> list:
    """Command steps nothing holds back and no earlier attempt failed (a failed one is started again with dispatch)"""
    if store.closed_at_of(run) is not None:
        return []
    ready, listed = [], ledger.list_tasks(run)
    # One run of a step at a time (two releases at once would collide); the next starts when it ends
    busy = {task.get("step") for task in listed if task.get("command") and task["status"] == ledger.STATUS_RUNNING}
    for task in listed:
        if (task.get("command") and task["step"] not in busy and task["status"] == ledger.STATUS_TODO and not task["attempts"]
                and not stops.is_stopped(run, task_id=task["id"])
                and not isinstance(ledger.dispatchable_task(run, task["id"]), Refusal)):
            ready.append(task)
            busy.add(task["step"])
    return ready


def start(run: Path, task_id: str, cwd: Path, owner_agent_id: Optional[str]) -> Union[dict, Refusal]:
    """The task becomes running and its command a detached job; the job record"""
    from . import wait_commands  # the job calls back into this module when it ends

    task = ledger.start_command(run, task_id)
    if isinstance(task, Refusal):
        return task
    args = SimpleNamespace(command=task["command"], label=f"{task_id} {task['step']}", task=task_id,
                           timeout_min=COMMAND_STILL_RUNNING_MINUTES, kill_after=None)
    record = wait_commands.new_record(args, run, cwd=cwd, owner_agent_id=owner_agent_id, is_flow_step=True)
    wait_commands.start_detached(record)
    return record


def start_ready(run: Path, cwd: Path, owner_agent_id: Optional[str]) -> list:
    """[{task_id, step, job, log}] of the command steps started now"""
    started = []
    for task in ready_commands(run):
        record = start(run, task["id"], cwd, owner_agent_id)
        if not isinstance(record, Refusal):
            started.append({"task_id": task["id"], "step": task["step"], "job": record["id"], "log": record["log"]})
    return started


def _lead_turns(run: Path, record: dict) -> Optional[int]:
    """Turns the lead took while the step ran, from its transcript; None when that cannot be read"""
    agent = roster.agent_by_id(run, record["owner_agent_id"]) if record["owner_agent_id"] else None
    if agent is None or not agent.transcript:
        return None
    try:
        return transcript_usage.read_usage(agent.transcript, record["started_at"], record["ended_at"]).turns
    except OSError:
        return None


def finish(record: dict) -> Optional[str]:
    """The job of a command step ended: record it and start what follows
    The message for the lead, or None when the next step is already running and nobody has to act
    """
    run, task_id = Path(record["run"]), record["task_id"]
    is_passed = record["status"] == "finished" and record["exit_code"] == 0
    task = ledger.end_command(run, task_id, is_passed, record["log"], record["exit_code"])
    if isinstance(task, Refusal):
        return f"{task_id} could not be closed ({task.code}); check the ledger"
    metrics.record_run_event(run, "flow_step", task, attempts=task["attempts"], step=task["step"],
                             minutes=round((record["ended_at"] - record["started_at"]) / 60, 1),
                             lead_turns=_lead_turns(run, record))
    if not is_passed:
        return f"{task_id} ({task['step']}) failed. Read the log, fix, then: orchestra_cli.py dispatch {task_id}"
    if start_ready(run, Path(record["cwd"]), record["owner_agent_id"]):
        return None
    waiting = [item["id"] for item in ledger.list_tasks(run) if item["status"] == ledger.STATUS_TODO
               and task_id in item.get("depends_on", [])]
    then = f" Ready: orchestra_cli.py dispatch {waiting[0]}" if waiting else " The flow is done."
    return f"{task_id} ({task['step']}) passed.{then}"
