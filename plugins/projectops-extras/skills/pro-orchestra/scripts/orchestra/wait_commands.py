"""`wait` — run a long command as a detached job that wakes its owner once when it ends, so nobody waits

Two forms. Default: start a detached job and return at once; the job wakes the agent that started it (the lead: whoever holds the seat) when it ends.
--here: run the job in this process, for a harness that wakes its session when a background command ends.
--worker tN / --workers: one watcher per run (worker_watch) wakes the lead only when there is something to act on.
The job record (<run>/jobs/<id>.json) is what `stop` reads: a stopped job or a closed run never wakes anyone.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import time
import uuid
from pathlib import Path

from . import caller_identity, detached, flows, inbox, job_object, ledger, roster, run_context, runtimes, seat, stops, store, wait_owner, worker_watch
from .refusal import Refusal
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
# A record this young may not have its process id yet
STARTING_SECONDS = 60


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
            "timeout_minutes": args.timeout_min or DEFAULT_TIMEOUT_MINUTES, "is_time_limit_told": args.timeout_min is not None,
            "kill_after_minutes": args.kill_after,
            "log": str(jobs_folder(run_text) / f"{job_id}.log"), "started_at": time.time(), "ended_at": None, "woke": None}


# The job's process

def _stop_tree(process: subprocess.Popen, record: dict) -> str:
    """The shell and everything it started > what could not be ended or is not known"""
    from . import stop_processes  # it imports this module

    left = job_object.end(record["job_object"]) if record.get("job_object") else None
    if left is not None:
        process.wait()
        return stop_processes.describe_left(record, left)
    started = record.get("pid_started_at")
    left = detached.end_tree(process.pid, started, None if os.name == "nt" else process.pid) if started else None
    process.kill()  # our own handle: safe even when the tree could not be listed
    process.wait()
    return stop_processes.describe_left(record, left) or stop_processes.describe_ungrouped(record)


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
        process, group = job_object.start(record["command"], shell=True, cwd=record["cwd"], stdin=subprocess.DEVNULL,
                                          stdout=log, stderr=subprocess.STDOUT, **detached.group_options())
        record.update(pid=process.pid, pgid=process.pid, pid_started_at=detached.process_start(process.pid),
                      job_object=group and group["name"])
        # Cancelled before the command started: the mark must not be overwritten, nor the command left running
        if store.read_json(_record_path(record), {}).get("status") == "stopped":
            record.update(status="stopped", not_ended=_stop_tree(process, record), exit_code=KILLED_EXIT_CODE,
                          ended_at=time.time())
            job_object.close(group)
            _save(record)
            return record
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
            record["not_ended"] = _stop_tree(process, record)
            exit_code, status = KILLED_EXIT_CODE, "timed_out"
        job_object.close(group)
    # `stop` may have ended it meanwhile: its mark stays
    if store.read_json(_record_path(record), {}).get("status") == "stopped":
        status = "stopped"
    record.update(exit_code=exit_code, status=status, ended_at=time.time())
    _save(record)
    return record


# Telling the lead

def _summary(record: dict) -> str:
    minutes = ((record["ended_at"] or time.time()) - record["started_at"]) / 60
    outcome = {"running": "still running,", "stopped": "stopped after", "lost": "gone without an end record, after",
               "timed_out": "killed at the --kill-after limit after"}.get(
        record["status"], f"finished with exit code {record['exit_code']} after")
    left = f"; {record['not_ended']}" if record.get("not_ended") else ""
    return f"job {record['id']} ({record['label']}): {outcome} {minutes:.1f} min{left}"


def _is_silenced(record: dict) -> bool:
    """Someone stopped this job, its task or agent, or closed the run: nobody is woken for it"""
    run = Path(record["run"])
    return (record["status"] == "stopped" or store.closed_at_of(run) is not None
            or stops.is_stopped(run, task_id=record["task_id"], agent_id=record["owner_agent_id"]))


def send_command(command: list | None) -> bool:
    if command is None:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=WAKE_SEND_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def wake_owner(record: dict, note: str | None = None, is_lead_only: bool = False) -> bool:
    """Tell the agent that started the job: a worker itself, else the lead seated now (not the one of back then)
    A worker that cannot be woken is told to the lead once, with why; an undelivered message waits in the inbox
    Carries the outcome, the time and the log path, never log text
    """
    if not record.get("run") or _is_silenced(record):
        return False
    run = Path(record["run"])
    text = (f"{_summary(record)}. {note + ' ' if note else ''}Log: {record['log']}. "
            f"Details: orchestra_cli.py wait --status {record['id']} --run {run.name}")
    worker = None if is_lead_only else wait_owner.worker_of(run, record["owner_agent_id"])
    if worker:
        why = wait_owner.why_unreachable(run, worker)
        if not why:
            if send_command(wait_owner.command_for(run, worker.agent_id, text)):
                return True
            why = "the message did not reach it"
        text = f"{text}. Its owner {worker.agent_id} was not woken: {why}"
    if send_command(wait_owner.lead_command(run, text)):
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
    if not record["run"] or wait_owner.command_for(Path(record["run"]), record["owner_agent_id"], "probe") is None:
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
    # "Still running" is said only to the owner who asked for a time limit
    record = run_job(record, on_time_limit=wake_owner if record.get("is_time_limit_told") else None)
    if record.get("is_flow_step") and record["status"] != "stopped":
        # No message when the next step started by itself
        note = flows.finish(record)
        record["woke"] = wake_owner(record, note, is_lead_only=True) if note else False
    else:
        record["woke"] = wake_owner(record)
    _save(record)
    return _answer(record, woke=record["woke"])


# Cancelling, and records whose process is gone

def _is_process_alive(record: dict) -> bool:
    return any(record.get(pid) and detached.process_start(record[pid]) == record.get(started)
               for pid, started in (("pid", "pid_started_at"), ("supervisor_pid", "supervisor_started_at")))


def _running_records(folder: Path) -> list:
    """(path, record) of jobs still running; one whose process is gone is marked lost and left out"""
    found = []
    for path in sorted(folder.glob(f"*{JOB_SUFFIX}")):
        record = store.read_json(path, {})
        if record.get("status") != "running":
            continue
        if os.name != "nt" and not _is_process_alive(record) and time.time() - record["started_at"] > STARTING_SECONDS:
            record.update(status="lost", ended_at=time.time())
            store.write_json(path, record, 0o600)
            continue
        found.append((path, record))
    return found


def _cancel(run: Path, job_id: str | None, task_id: str | None, is_all_workers: bool) -> dict:
    """End waits without a word: the job's processes are stopped and watched workers are dropped"""
    from . import stop_processes  # it imports this module

    def is_wanted(record: dict) -> bool:
        if job_id:
            return record.get("id") == job_id
        worker_task = record.get("worker_task")
        return bool(worker_task) if is_all_workers else task_id in (worker_task, record.get("task_id"))

    jobs = [(path, record) for path, record in _running_records(jobs_folder(str(run))) if is_wanted(record)]
    problems = [problem for problem in (stop_processes.stop_job(path, record) for path, record in jobs) if problem]
    tasks = worker_watch.cancel(run, None if is_all_workers else task_id) if (is_all_workers or task_id) else []
    answer = {"ok": not problems, "summary": f"cancelled {len(jobs)} job(s) and {len(tasks)} watched task(s); nobody is told",
              "jobs": [record["id"] for _, record in jobs], "tasks": tasks}
    if problems:
        answer.update(code="not_ended", summary=f"{answer['summary']}; {'; '.join(problems)}", not_ended=problems,
                      next="look at those processes yourself; nothing else was touched")
    return answer


# Watching workers: one watcher per run

def _deliver(run: Path, words: str) -> None:
    """Wake the lead seated now; an undelivered message waits in the inbox"""
    text = f"workers: {words}. See orchestra_cli.py status"
    if not send_command(wait_owner.lead_command(run, text)) and not inbox.text_refusal(text):
        inbox.add(run, "job", "report", None, text)


def _watch_run(run: Path, is_here: bool) -> dict:
    """--here: the answer is the message (the harness wakes on exit); detached: the watcher sends it and goes on"""
    deliver = (lambda words: None) if is_here else (lambda words: _deliver(run, words))
    leader = seat.holder_entry(run) or {}

    def is_silenced() -> bool:
        # A --here watcher answers the session that started it: after a new lead took over it says nothing
        is_replaced = is_here and (seat.holder_entry(run) or {}).get("agent_id") != leader.get("agent_id")
        return is_replaced or store.closed_at_of(run) is not None or stops.is_stopped(run)

    return worker_watch.watch(run, deliver, is_silenced, is_once=is_here)


def start_watcher(run_id: str) -> None:
    """The run's detached watcher; a second one finds the first and ends"""
    detached.start_cli(["wait", "--run-watch", "--run", run_id])


def _watch_workers(args, located) -> dict:
    """wait --worker tN (repeatable) / --workers: add to the run's one watcher, starting it if none runs"""
    run = located.run
    for task_id in args.worker or []:
        task = ledger.get_task(run, task_id)
        if isinstance(task, Refusal):
            return {"ok": False, "code": task.code, "summary": f"no task {task_id} in this run",
                    "next": "orchestra_cli.py status"}
    worker_watch.add(run, args.worker or [], args.workers)
    if args.here:
        return _watch_run(run, True)
    if wait_owner.lead_command(run, "probe") is None:
        return {"ok": False, "code": "no_wake_way",
                "summary": "nothing can wake this session from outside (no current run with a reachable lead)",
                "next": "run the same command with --here as a background command of your harness "
                        "(Claude Code: run_in_background true, timeout 7200000)"}
    start_watcher(located.run_id)
    return {"ok": True, "summary": "watching; you are woken on a report, failure, stall or ended worker",
            "next": "end your turn or answer the user"}


def cmd_wait(args) -> dict:
    if args.run_job:
        return _supervise(Path(args.run_job))
    located = run_context.locate_run(args)
    run = None if isinstance(located, dict) else located.run
    if args.cancel is not None or args.is_all_workers:
        if not (args.cancel or args.task or args.is_all_workers):
            return {"ok": False, "code": "bad_args", "summary": "--cancel needs a job id, --task or --all-workers",
                    "next": "orchestra_cli.py wait --list"}
        return located if run is None else _cancel(run, args.cancel or None, args.task, args.is_all_workers)
    if args.run_watch and run:
        return _watch_run(run, False)
    if args.worker or args.workers:
        return located if run is None else _watch_workers(args, located)
    folders = [jobs_folder(str(run))] if run else []
    folders.append(jobs_folder(None))
    if args.status:
        for folder in folders:
            record = store.read_json(folder / f"{args.status}{JOB_SUFFIX}", {})
            if record:
                return _answer(record, woke=record["woke"])
        return {"ok": False, "code": "unknown_job", "summary": f"no job {args.status}", "next": "wait --list"}
    if args.list:
        for folder in folders:
            _running_records(folder)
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
    wait.add_argument("--timeout-min", type=float,
                      help="only when given: after this long you are told it is still running (the job goes on)")
    wait.add_argument("--kill-after", type=float, help="minutes after which the job is killed (default: never)")
    wait.add_argument("--here", action="store_true", help="run it in this process (use as a harness background command)")
    wait.add_argument("--status", metavar="JOB", help="show one job")
    wait.add_argument("--list", action="store_true", help="show recent jobs")
    wait.add_argument("--worker", metavar="TASK", action="append",
                      help="watch this task's worker (repeatable): woken on report, failure, stall or ended worker")
    wait.add_argument("--workers", action="store_true", help="watch every worker of the run with one watcher")
    wait.add_argument("--cancel", nargs="?", const="", metavar="JOB",
                      help="end a wait silently: a job id, or with --task tN")
    wait.add_argument("--all-workers", dest="is_all_workers", action="store_true", help="end every worker wait silently")
    wait.add_argument("--run-job", help=argparse.SUPPRESS)
    wait.add_argument("--run-watch", action="store_true", help=argparse.SUPPRESS)
    wait.set_defaults(handler=cmd_wait)
