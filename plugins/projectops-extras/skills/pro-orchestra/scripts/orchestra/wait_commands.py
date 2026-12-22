"""`wait` — run a long command as a detached job that wakes the lead once when it ends, so the lead never waits

Two forms. Default: start a detached job and return at once; the job wakes whoever holds the lead seat when it ends.
--here: run the job in this process, for a harness that wakes its session when a background command ends.
--worker tN: the job watches one task instead of a command and ends once its worker reports, fails or ends.
The job record (<run>/jobs/<id>.json) is what `stop` reads: a stopped job or a closed run never wakes anyone.
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from . import brief, caller_identity, detached, flows, inbox, ledger, roster, run_context, runtimes, seat, stops, store
from .refusal import Refusal
from .shell_words import quoted
from .statuses import ACTIVE_STATUSES, STATUS_TODO
from .projectops_paths import prepare_log_dir

DEFAULT_TIMEOUT_MINUTES = 30
JOBS_FOLDER_NAME = "jobs"
JOB_SUFFIX = ".json"
# Exit code recorded for a job killed at --kill-after (the shell convention for timeout)
KILLED_EXIT_CODE = 124
SKILL_NAME = "orchestra"
WAKE_SEND_TIMEOUT_SECONDS = 60
# Words of the command shown when no --label is given: the whole line may hold secrets
LABEL_WORDS = 2
RECENT_JOBS = 20
# --worker: statuses in which the worker still has the task; seconds between two looks at it
WORKER_WAITING_STATUSES = (STATUS_TODO, *ACTIVE_STATUSES)
WORKER_POLL_SECONDS = 20


def jobs_folder(run: str | None) -> Path:
    """The run's jobs folder; a job started without a run is kept with the logs"""
    return Path(run) / JOBS_FOLDER_NAME if run else prepare_log_dir(SKILL_NAME) / JOBS_FOLDER_NAME


def _record_path(record: dict) -> Path:
    return jobs_folder(record["run"]) / f"{record['id']}{JOB_SUFFIX}"


def _save(record: dict) -> None:
    path = _record_path(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    store.write_json(path, record, 0o600)


def new_record(args, run: Path | None, cwd: Path | None = None, owner_agent_id: str | None = None,
               is_flow_step: bool = False) -> dict:
    job_id = f"j{time.strftime('%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    run_text = str(run) if run else None
    return {"id": job_id, "label": args.label or " ".join(args.command.split()[:LABEL_WORDS]), "command": args.command,
            "cwd": str(cwd or Path.cwd()), "is_flow_step": is_flow_step, "pid": None, "pgid": None, "pid_started_at": None,
            "owner_agent_id": owner_agent_id or (caller_identity.known_agent_id(run) if run else caller_identity.environment_agent_id()),
            "run": run_text, "task_id": args.task, "status": "running", "exit_code": None,
            "timeout_minutes": args.timeout_min, "kill_after_minutes": args.kill_after,
            "log": str(jobs_folder(run_text) / f"{job_id}.log"), "started_at": time.time(), "ended_at": None, "woke": None}


# The job's process

def _stop_tree(process: subprocess.Popen) -> None:
    """The shell and what it started"""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # it ended by itself between the time limit and this call
    process.wait()


def _wait_minutes(process: subprocess.Popen, started_at: float, minutes: float | None) -> int | None:
    """Exit code, or None when the job is still running that many minutes after its start (None: no limit)"""
    remaining = None if minutes is None else max(0.0, started_at + minutes * 60 - time.time())
    try:
        return process.wait(remaining)
    except subprocess.TimeoutExpired:
        return None


def run_job(record: dict, on_time_limit=None) -> dict:
    """Run the command into its log > at the time limit say so and go on > at --kill-after stop it > save the outcome"""
    Path(record["log"]).parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(record["log"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as log:
        process = subprocess.Popen(record["command"], shell=True, cwd=record["cwd"], stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, **detached.group_options())
        record.update(pid=process.pid, pgid=process.pid, pid_started_at=detached.process_start(process.pid))
        _save(record)
        kill_after = record["kill_after_minutes"]
        if kill_after is None or record["timeout_minutes"] < kill_after:
            exit_code = _wait_minutes(process, record["started_at"], record["timeout_minutes"])
            if exit_code is None:
                if on_time_limit:
                    on_time_limit(record)
                exit_code = _wait_minutes(process, record["started_at"], kill_after)
        else:
            exit_code = _wait_minutes(process, record["started_at"], kill_after)
        status = "finished"
        if exit_code is None:
            _stop_tree(process)
            exit_code, status = KILLED_EXIT_CODE, "timed_out"
    # `stop` may have ended it meanwhile: its mark stays
    if store.read_json(_record_path(record), {}).get("status") == "stopped":
        status = "stopped"
    record.update(exit_code=exit_code, status=status, ended_at=time.time())
    _save(record)
    return record


# Telling the lead

def _summary(record: dict) -> str:
    minutes = ((record["ended_at"] or time.time()) - record["started_at"]) / 60
    outcome = {"running": "still running,", "stopped": "stopped after",
               "timed_out": "killed at the --kill-after limit after"}.get(
        record["status"], f"finished with exit code {record['exit_code']} after")
    return f"job {record['id']} ({record['label']}): {outcome} {minutes:.1f} min"


def _is_silenced(record: dict) -> bool:
    """Someone stopped this job, its task or agent, or closed the run: nobody is woken for it"""
    run = Path(record["run"])
    return (record["status"] == "stopped" or store.closed_at_of(run) is not None
            or stops.is_stopped(run, task_id=record["task_id"], agent_id=record["owner_agent_id"]))


def lead_wake_command(run: Path, text: str) -> list | None:
    """Command line that wakes the current lead. None without a seated lead or a runtime that can be told from outside"""
    holder = seat.holder_entry(run)
    if holder is None:
        return None
    agent = roster.agent_by_id(run, holder["agent_id"])
    if agent is None or not agent.runtime:
        return None
    return runtimes.wake_command(agent.runtime, agent.runtime_ref or holder["agent_id"], text)


def _send(command: list | None) -> bool:
    if command is None:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=WAKE_SEND_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def wake_lead(record: dict, note: str | None = None) -> bool:
    """Tell the lead seated now (not the one that started the job); an undelivered message waits in the inbox
    Carries the outcome, the time and the log path, never log text
    """
    if not record.get("run") or _is_silenced(record):
        return False
    run = Path(record["run"])
    text = (f"{_summary(record)}. {note + ' ' if note else ''}Log: {record['log']}. "
            f"Details: orchestra_cli.py wait --status {record['id']} --run {run.name}")
    if _send(lead_wake_command(run, text)):
        return True
    if not inbox.text_refusal(text):
        inbox.add(run, "job", "report", record["task_id"], text)
    return False


# Command

def _answer(record: dict, **extra) -> dict:
    return {"ok": True, "summary": _summary(record), "job": record["id"], "status": record["status"],
            "exit_code": record["exit_code"], "log": record["log"], **extra}


def start_detached(record: dict) -> None:
    """Save the record and run it in its own process"""
    _save(record)
    detached.start_cli(["wait", "--run-job", str(_record_path(record))])


def _start_detached(record: dict) -> dict:
    if not record["run"] or lead_wake_command(Path(record["run"]), "probe") is None:
        return {"ok": False, "code": "no_wake_way",
                "summary": "nothing can wake this session from outside (no current run with a reachable lead)",
                "next": "run the same command with --here as a background command of your harness "
                        "(Claude Code: run_in_background true); it ends when the job ends"}
    start_detached(record)
    return _answer(record, next="end your turn or answer the user; you are woken when the job ends")


def _supervise(record_path: Path) -> dict:
    """The detached process of one job"""
    record = store.read_json(record_path, {})
    # Kept so a lead take can tell a live wait from a lost one
    record.update(supervisor_pid=os.getpid(), supervisor_started_at=detached.process_start(os.getpid()))
    record = run_job(record, on_time_limit=wake_lead)
    if record.get("is_flow_step") and record["status"] != "stopped":
        # No message when the next step started by itself
        note = flows.finish(record)
        record["woke"] = wake_lead(record, note) if note else False
    else:
        record["woke"] = wake_lead(record, _worker_note(record))
    _save(record)
    return _answer(record, woke=record["woke"])


# Waiting for one worker

def _watch_task(run: Path, task_id: str) -> dict:
    """The job's own loop: look at the task until its worker no longer holds it, or its runtime shows the worker ended"""
    while True:
        task = ledger.get_task(run, task_id)
        if isinstance(task, Refusal):
            return {"ok": False, "code": task.code, "summary": f"task {task_id} cannot be read"}
        if task.get("status") not in WORKER_WAITING_STATUSES:
            return {"ok": True, "summary": f"task {task_id} is {task.get('status')}", "status": task.get("status")}
        if _has_worker_ended(run, task):
            return {"ok": True, "summary": f"the worker of {task_id} ended while the task is {task.get('status')}",
                    "status": task.get("status")}
        time.sleep(WORKER_POLL_SECONDS)


def _has_worker_ended(run: Path, task: dict) -> bool:
    """The worker's runtime lists it as no longer working (unknown counts as still working)"""
    agent = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
    runtime = runtimes.get(agent.runtime) if agent and agent.runtime else None
    states = runtime.live_states() if runtime and agent.runtime_ref else None
    return isinstance(states, dict) and states.get(agent.runtime_ref) is False


def _worker_note(record: dict) -> str | None:
    """Where the watched task stands now, for the wake-up of a --worker job"""
    if not record.get("worker_task") or not record.get("run"):
        return None
    task = ledger.get_task(Path(record["run"]), record["worker_task"])
    status = "unknown" if isinstance(task, Refusal) else task.get("status")
    return f"Task {record['worker_task']} is {status}: orchestra_cli.py status shows it."


def _worker_record(args, located) -> dict:
    """A job whose command watches one task of the run, labeled after it"""
    task = ledger.get_task(located.run, args.worker)
    if isinstance(task, Refusal):
        return {"ok": False, "code": task.code, "summary": f"no task {args.worker} in this run", "next": "orchestra_cli.py status"}
    args.command = f"{brief.cli_command()} wait --watch-task {quoted(args.worker)} --run {quoted(located.run_id)}"
    args.label = args.label or f"worker {args.worker}"
    args.task = args.task or args.worker
    record = new_record(args, located.run)
    record["worker_task"] = args.worker
    return record


def start_worker_wait(run: Path, run_id: str, task_id: str) -> str:
    """A detached job that waits for one task's worker and wakes the lead seated then; returns the job id"""
    args = SimpleNamespace(command=f"{brief.cli_command()} wait --watch-task {quoted(task_id)} --run {quoted(run_id)}",
                           label=f"worker {task_id}", task=task_id, timeout_min=DEFAULT_TIMEOUT_MINUTES, kill_after=None)
    record = new_record(args, run)
    record["worker_task"] = task_id
    start_detached(record)
    return record["id"]


def cmd_wait(args) -> dict:
    if args.run_job:
        return _supervise(Path(args.run_job))
    located = run_context.locate_run(args)
    run = None if isinstance(located, dict) else located.run
    if args.watch_task and run:
        return _watch_task(run, args.watch_task)
    if args.worker:
        if run is None:
            return located
        record = _worker_record(args, located)
        if "id" not in record:
            return record
        record["is_here"] = bool(args.here)
        return _answer(run_job(record)) if args.here else _start_detached(record)
    folders = [jobs_folder(str(run))] if run else []
    folders.append(jobs_folder(None))
    if args.status:
        for folder in folders:
            record = store.read_json(folder / f"{args.status}{JOB_SUFFIX}", {})
            if record:
                return _answer(record, woke=record["woke"])
        return {"ok": False, "code": "unknown_job", "summary": f"no job {args.status}", "next": "wait --list"}
    if args.list:
        paths = sorted((path for folder in folders for path in folder.glob(f"*{JOB_SUFFIX}")), key=lambda p: p.name)
        jobs = [_summary(record) for record in (store.read_json(path, {}) for path in paths[-RECENT_JOBS:]) if record]
        return {"ok": True, "summary": f"{len(jobs)} recent jobs", "jobs": jobs}
    if not args.command:
        return {"ok": False, "code": "bad_args", "summary": "--for needs the command to run",
                "next": 'orchestra_cli.py wait --for "<command>"'}
    record = new_record(args, run)
    return _answer(run_job(record)) if args.here else _start_detached(record)


def register(commands, common: argparse.ArgumentParser) -> None:
    wait = commands.add_parser("wait", parents=[common, run_context.run_option_parser()],
                               help="run a long command as a job that wakes the lead, instead of waiting for it")
    wait.add_argument("--for", dest="command", help="the command line to run")
    wait.add_argument("--label", help="short name shown in the wake-up message")
    wait.add_argument("--task", help="task id this job belongs to")
    wait.add_argument("--timeout-min", type=float, default=DEFAULT_TIMEOUT_MINUTES,
                      help="after this long the lead is told it is still running (the job goes on)")
    wait.add_argument("--kill-after", type=float, help="minutes after which the job is killed (default: never)")
    wait.add_argument("--here", action="store_true", help="run it in this process (use as a harness background command)")
    wait.add_argument("--status", metavar="JOB", help="show one job")
    wait.add_argument("--list", action="store_true", help="show recent jobs")
    wait.add_argument("--worker", metavar="TASK", help="wait for the worker of this task instead of a command: you are woken "
                                                       "once it reports, fails or its runtime shows it ended")
    wait.add_argument("--run-job", help=argparse.SUPPRESS)
    wait.add_argument("--watch-task", help=argparse.SUPPRESS)
    wait.set_defaults(handler=cmd_wait)
