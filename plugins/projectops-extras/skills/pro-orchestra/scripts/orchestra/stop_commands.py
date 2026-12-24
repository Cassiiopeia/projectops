"""stop and resume of orchestra_cli: one stop reaches a worker and everything below it, or the whole run
Order: flag (nothing new starts) > runtime sessions, deepest first > git state written down > jobs and processes > check
"""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from . import ledger, roster, runtimes, seat, stop_processes, stops
from .run_context import RunContext, in_run, run_option_parser

LEAD_ROLE_NAME = "lead"
MAX_LISTED_FILES = 10
GIT_TIMEOUT_SECONDS = 20
STOPPED, STILL_RUNNING, UNKNOWN = "stopped", "still_running", "unknown"
# Roster kinds that live inside their parent's session
CHILD_WITHOUT_SESSION = (roster.KIND_SUBAGENT, roster.KIND_JOB)


def cmd_stop(args) -> dict:
    def execute(context: RunContext) -> dict:
        task_ids, targets = _scope(context.run, args)
        if targets is None:
            return _bad_target(context)
        agent_ids = {target["agent_id"] for target in targets}
        not_ended: list = []
        if not args.is_check_only:
            stops.raise_flag(context.run, task_ids, agent_ids, args.is_whole_run)
        rows = _rows_of(targets)
        _add_children(targets, rows)
        agent_ids = {target["agent_id"] for target in targets}
        if not args.is_check_only:
            stops.raise_flag(context.run, task_ids, agent_ids, args.is_whole_run)
            # Deepest first: a parent ended first could start its child's replacement
            for target in reversed(targets):
                _end_session(target, rows)
            for path, record in stop_processes.running_jobs(context.run, set(task_ids), agent_ids, args.is_whole_run):
                problem = stop_processes.stop_job(path, record)
                if problem:
                    not_ended.append(problem)
        pids = stop_processes.pids_of(agent_ids)
        left = stop_processes.pids_of(agent_ids) if args.is_check_only else stop_processes.terminate(pids)
        report = _report(targets, left)
        running = [row["agent_id"] for row in report if row["state"] == STILL_RUNNING]
        unknown = [row["agent_id"] for row in report if row["state"] == UNKNOWN]
        answer = {"ok": not running, "code": "still_running" if running else "stopped_unverified" if unknown else "stopped",
                "run_id": context.run_id, "tasks": task_ids, "stopped": report,
                "summary": context.texts.text("stop.done", count=len(report) - len(running) - len(unknown),
                                              running=len(running), unknown=len(unknown)),
                "next": "stop --verify in 30 seconds" if running or unknown else
                        "resume with the same target lowers the flag; send the worker its next order to go on"}
        if not_ended:
            answer.update(ok=False, code="still_running", not_ended=not_ended,
                          summary=f"{answer['summary']} {'; '.join(not_ended)}")
        return answer

    return in_run(args, execute)


def cmd_resume(args) -> dict:
    def execute(context: RunContext) -> dict:
        task_ids, targets = _scope(context.run, args)
        if targets is None:
            return _bad_target(context)
        _add_children(targets, _rows_of(targets))
        stops.lower_flag(context.run, task_ids, {target["agent_id"] for target in targets}, args.is_whole_run)
        return {"ok": True, "code": "resumed", "run_id": context.run_id, "tasks": task_ids,
                "summary": context.texts.text("stop.resumed"),
                "next": "send each worker its next order (orchestra_cli.py send): it goes on in the same conversation"}

    return in_run(args, execute)


def _bad_target(context: RunContext) -> dict:
    return {"ok": False, "code": "bad_target", "run_id": context.run_id, "summary": context.texts.text("stop.bad_target"),
            "next": "name a task id of this run, --agent <id of the roster>, or --all"}


def _scope(run: Path, args) -> tuple:
    """(task ids, [{agent_id, ref, runtime}] parents before children); targets None when nothing matches"""
    tasks = ledger.list_tasks(run)
    listing = roster.snapshot(run)
    lead_ids = {entry.get("agent_id") for role, entry in listing["roles"].items() if role == LEAD_ROLE_NAME}
    agents = listing["agents"]
    if args.is_whole_run:
        task_ids = [task["id"] for task in tasks if task.get("status") in ledger.HELD_STATUSES]
        first = [agent_id for agent_id in agents if agent_id not in lead_ids]
    elif args.task_id:
        task = next((task for task in tasks if task["id"] == args.task_id), None)
        if task is None:
            return [], None
        task_ids, first = [task["id"]], [task["agent_id"]] if task.get("agent_id") else []
    else:
        if args.agent_id not in agents or args.agent_id in lead_ids:
            return [], None
        task_ids = [task["id"] for task in tasks if task.get("agent_id") == args.agent_id]
        first = [args.agent_id]
    ordered = list(dict.fromkeys(first))
    for agent_id in ordered:
        ordered += [child["agent_id"] for child in roster.children_of(run, agent_id) if child["agent_id"] not in ordered]
    targets = []
    for agent_id in ordered:
        entry = agents.get(agent_id) or {}
        targets.append({"agent_id": agent_id, "ref": entry.get("runtime_ref") or agent_id, "runtime": entry.get("runtime"),
                        "kind": entry.get("kind"), "parent": entry.get("parent")})
    return task_ids, targets


def _rows_of(targets: list) -> dict:
    """{runtime name: {session ref: {folder, parent, is_working}}} for the runtimes that can list their sessions"""
    rows = {}
    for name in {target["runtime"] for target in targets}:
        runtime = runtimes.get(name or "")
        rows[name] = runtime.session_rows() if runtime else None
    return rows


def _add_children(targets: list, rows: dict) -> None:
    """Sessions the runtime shows under a target that the roster never heard of"""
    known = {target["ref"] for target in targets}
    for target in targets:
        for ref, row in (rows.get(target["runtime"]) or {}).items():
            if row["parent"] == target["ref"] and ref not in known:
                known.add(ref)
                targets.append({"agent_id": ref, "ref": ref, "runtime": target["runtime"]})


def _end_session(target: dict, rows: dict) -> None:
    """The worktree state first (no commit, no stash), then the runtime ends the session"""
    row = (rows.get(target["runtime"]) or {}).get(target["ref"])
    if row and row["folder"]:
        target["git"] = _git_state(row["folder"])
    runtime = runtimes.get(target["runtime"] or "")
    if runtime is not None:
        runtime.end_session(target["ref"])


def _git_state(folder: str) -> dict:
    """What a stopped worker leaves behind: changed files and commits not pushed"""
    def lines(*words: str) -> list:
        try:
            answer = subprocess.run(["git", "-C", folder, *words], capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=GIT_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            return []
        return answer.stdout.splitlines() if answer.returncode == 0 else []

    changed = lines("status", "--porcelain")
    return {"folder": os.path.basename(folder), "changed": len(changed), "files": changed[:MAX_LISTED_FILES],
            "unpushed": len(lines("log", "--oneline", "@{u}.."))}


def _report(targets: list, left_pids: list) -> list:
    """What is true now per target: the runtime is asked again; what cannot be asked is unknown, never stopped"""
    states = {}
    report = []
    for target in targets:
        name = target["runtime"]
        if name not in states:
            runtime = runtimes.get(name or "")
            states[name] = runtime.live_states() if runtime else None
        is_working = (states[name] or {}).get(target["ref"])
        state = UNKNOWN if is_working is None else STILL_RUNNING if is_working else STOPPED
        report.append({"agent_id": target["agent_id"], "state": state, **({"git": target["git"]} if "git" in target else {})})
    if not left_pids:
        _settle_children(targets, report)
    if left_pids:
        report.append({"agent_id": "processes", "state": STILL_RUNNING, "pids": left_pids})
    return report


def _settle_children(targets: list, report: list) -> None:
    """A sub-agent or job has no session to ask: it is stopped when its parent session is, where ending one ends both"""
    rows = {row["agent_id"]: row for row in report}
    runtime_of = {target["agent_id"]: target["runtime"] for target in targets}
    # Parents come before children, so a job of a settled sub-agent follows
    ending_sessions = {agent_id for agent_id, row in rows.items() if row["state"] == STOPPED
                       and getattr(runtimes.get(runtime_of[agent_id] or ""), "ends_children_with_session", False)}
    for target in targets:
        row = rows[target["agent_id"]]
        if row["state"] == UNKNOWN and target.get("kind") in CHILD_WITHOUT_SESSION and target.get("parent") in ending_sessions:
            row.update(state=STOPPED, proof="ended with its parent session")
            ending_sessions.add(target["agent_id"])


def register(commands_parser: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    for name, handler, text in (("stop", cmd_stop, "stop a task's worker, one agent or the run, with everything below (lead)"),
                                ("resume", cmd_resume, "lower the stop flag of the same target (lead)")):
        command = commands_parser.add_parser(name, parents=[common, run_option_parser()], help=text)
        command.add_argument("task_id", nargs="?", help="the task whose worker to stop")
        command.add_argument("--agent", dest="agent_id", help="one agent of the roster")
        command.add_argument("--all", dest="is_whole_run", action="store_true", help="the whole run")
        command.set_defaults(handler=handler, lead_only=seat.always, is_check_only=False)
        if name == "stop":
            command.add_argument("--verify", dest="is_check_only", action="store_true", help="only look again, change nothing")
