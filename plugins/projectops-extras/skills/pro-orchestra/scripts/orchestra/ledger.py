"""Task ledger of one run: add, claim, heartbeat, report, verify, fail, interrupt, ready tasks
Every change and every read runs under the ledger file lock; a change is written back whole
"""
from __future__ import annotations

import contextlib
import copy
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Collection, Iterator, Optional, Sequence, Union

from . import checkpoints, metrics, roster, store
from .defaults import DEFAULTS
from .leases import bad_lease_refusal, has_passed, is_valid_lease_minutes, is_within_minutes, lease_end_text, now_text
from .refusal import Refusal
from .scopes import is_valid_scope, scopes_overlap

# A task is a plain dict (the ledger.json record); a request the ledger declines is a Refusal
Task = dict

STATUS_TODO = "todo"
STATUS_CLAIMED = "claimed"
STATUS_RUNNING = "running"
STATUS_REPORTED = "reported"
STATUS_VERIFIED = "verified"
STATUS_FAILED = "failed"
STATUS_INTERRUPTED = "interrupted"
STATUS_CANCELLED = "cancelled"
# A worker holds the task: its files count as in use and its lease can expire
ACTIVE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING)
# A worker can take these over (failed only while retries remain)
CLAIMABLE_STATUSES = (STATUS_TODO, STATUS_INTERRUPTED, STATUS_FAILED)
# A failed or lost task counts its attempts against the retry cap (a lost worker is lost for good: no endless re-dispatch)
ATTEMPT_COUNTED_STATUSES = (STATUS_FAILED, STATUS_INTERRUPTED)
# Failing is possible while the work is held, and after a report the lead rejects
FAILABLE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING, STATUS_REPORTED)
# Interrupting also covers finished work sent back (a merge conflict after verify)
INTERRUPTIBLE_STATUSES = (STATUS_CLAIMED, STATUS_RUNNING, STATUS_REPORTED, STATUS_VERIFIED)

# fail > what to do next
ACTION_RETRY_SAME = "retry_same"
ACTION_RETRY_OTHER_MODEL = "retry_other_model"
ACTION_STOP_AND_ASK = "stop_and_ask"

# resume record keys (a worker continues from these instead of restarting)
RESUME_KEYS = ("transcript", "worktree", "diff_ref", "checkpoint")
# claim returns this extra key (not stored) when the checkpoint folder could not be created; the claim itself still stands
CHECKPOINT_PROBLEM_KEY = "checkpoint_problem"
# Task ids are t1, t2, ...; the number never repeats
TASK_ID_PATTERN = re.compile(r"t(\d+)")


@dataclass(frozen=True)
class RetryPolicy:
    """Failures before retrying on another model / before stopping the task (defaults.py is the source)"""
    other_model_after_failures: int = DEFAULTS["retry"]["other_model_after_failures"]
    stop_after_failures: int = DEFAULTS["retry"]["stop_after_failures"]

    def action_after(self, failure_count: int) -> str:
        if self.has_stopped_after(failure_count):
            return ACTION_STOP_AND_ASK
        if failure_count >= self.other_model_after_failures:
            return ACTION_RETRY_OTHER_MODEL
        return ACTION_RETRY_SAME

    def has_stopped_after(self, failure_count: int) -> bool:
        return failure_count >= self.stop_after_failures


DEFAULT_RETRY_POLICY = RetryPolicy()


# Changing tasks

def add(run: Path, title: str, kind: str, scope: Sequence[str], depends_on: Sequence[str] = (),
        valid_kinds: Optional[Collection[str]] = None) -> Union[Task, Refusal]:
    """New todo task with the next id (t1, t2, ...): check title, kind, scope > check dependencies > append"""
    kinds = DEFAULTS["kinds"] if valid_kinds is None else valid_kinds
    if not isinstance(title, str) or not title.strip():
        return Refusal("bad_title")
    if kind not in kinds:
        return Refusal("unknown_kind", {"kind": kind, "kinds": sorted(kinds)})
    if not is_valid_scope(scope):
        return Refusal("bad_scope")
    if not _is_list_of_text(depends_on):
        return Refusal("bad_dependencies")
    wanted_dependencies = list(dict.fromkeys(depends_on))

    def append_task(tasks: list) -> Union[Task, Refusal]:
        closed_refusal = run_closed_refusal(run)
        if closed_refusal:
            return closed_refusal
        known_ids = {task.get("id") for task in tasks}
        missing = [dependency for dependency in wanted_dependencies if dependency not in known_ids]
        if missing:
            return Refusal("unknown_dependency", {"missing": missing})
        task = _new_task(_next_task_id(tasks), title.strip(), kind, [entry.strip() for entry in scope],
                         wanted_dependencies)
        tasks.append(task)
        return copy.deepcopy(task)

    return _change_tasks(run, append_task)


def claim(run: Path, task_id: str, role: str, agent_id: str, runtime: Optional[str], profile: Optional[str],
          model: Optional[str], lease_minutes: float, allow_overlap: bool = False,
          retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY, session_id: Optional[str] = None) -> Union[Task, Refusal]:
    """Worker takes a task: check status, dependencies, scope overlap, task id > bind session > owner, lease, start time > checkpoint folder
    Exactly one of several simultaneous claims wins; the others see already_claimed
    session_id, when given, is bound to the worker in the roster; a refused binding leaves the task untouched
    """
    refusal = roster.role_name_refusal(role) or (None if is_valid_lease_minutes(lease_minutes) else bad_lease_refusal(lease_minutes))
    if refusal:
        return refusal

    checkpoint_problems: list = []

    def take(task: Task, tasks: list) -> Optional[Refusal]:
        refusal = (run_closed_refusal(run) or _claim_status_refusal(task, retry_policy)
                   or _pending_dependency_refusal(task, tasks)
                   or (None if allow_overlap else _scope_overlap_refusal(task, tasks))
                   or checkpoints.unsafe_task_id_refusal(task["id"]))
        if refusal:
            return refusal
        if session_id is not None:
            # Lock order: ledger (held here), then roster (taken inside bind_session); roster code never takes the ledger lock
            binding = roster.bind_session(run, session_id, agent_id,
                                          {"role": role, "runtime": runtime, "profile": profile})
            if isinstance(binding, Refusal):
                return binding
        task.update({"status": STATUS_CLAIMED, "owner_role": role, "agent_id": agent_id, "runtime": runtime,
                     "profile": profile, "model": model, "lease_until": lease_end_text(lease_minutes),
                     "dispatched_at": None})
        task["metrics"] = {"started": now_text(), "ended": None}
        # Folder for the worker's partial results (a taken-over task keeps what the lost worker saved);
        # a folder that cannot be made does not undo the claim: the returned task carries CHECKPOINT_PROBLEM_KEY
        problem = checkpoints.create_checkpoint_dir(run, task["id"])
        if problem:
            checkpoint_problems.append(problem)
        return None

    outcome = _change_one_task(run, task_id, take)
    _record_metric(run, metrics.EVENT_CLAIM, outcome)
    if checkpoint_problems and not isinstance(outcome, Refusal):
        outcome[CHECKPOINT_PROBLEM_KEY] = checkpoint_problems[0]
    return outcome


def heartbeat(run: Path, task_id: str, lease_minutes: float,
              agent_id: Optional[str] = None) -> Union[Task, Refusal]:
    """Worker renews its lease (the first heartbeat moves claimed to running)
    agent_id, when given, must be the agent that holds the task
    """
    if not is_valid_lease_minutes(lease_minutes):
        return bad_lease_refusal(lease_minutes)

    def renew(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] not in ACTIVE_STATUSES:
            return _wrong_status_refusal("not_active", task)
        if _is_other_agent(task, agent_id):
            return _not_owner_refusal(task, agent_id)
        task.update({"status": STATUS_RUNNING, "lease_until": lease_end_text(lease_minutes)})
        return None

    return _change_one_task(run, task_id, renew)


def report(run: Path, task_id: str, summary: str, paths: Sequence[str],
           agent_id: Optional[str] = None) -> Union[Task, Refusal]:
    """Worker hands in the result: active > reported with summary and file paths, lease released
    Earlier failure reasons stay in result.failures; agent_id, when given, must be the agent that holds the task
    """
    def hand_in(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] not in ACTIVE_STATUSES:
            return _wrong_status_refusal("not_active", task)
        if _is_other_agent(task, agent_id):
            return _not_owner_refusal(task, agent_id)
        task.update({"status": STATUS_REPORTED, "lease_until": None,
                     "result": {"summary": summary, "paths": list(paths), "failures": _failures_of(task)}})
        task["metrics"]["ended"] = now_text()
        return None

    outcome = _change_one_task(run, task_id, hand_in)
    _record_metric(run, metrics.EVENT_REPORT, outcome)
    return outcome


def verify(run: Path, task_id: str) -> Union[Task, Refusal]:
    """Lead accepts a reported task: reported > verified (its dependants become ready)"""
    def accept(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] != STATUS_REPORTED:
            return _wrong_status_refusal("not_reported", task)
        task["status"] = STATUS_VERIFIED
        return None

    outcome = _change_one_task(run, task_id, accept)
    _record_metric(run, metrics.EVENT_VERIFY, outcome)
    return outcome


def fail(run: Path, task_id: str, reason: str, retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY,
         agent_id: Optional[str] = None) -> Union[dict, Refusal]:
    """A failed attempt: attempts + 1, {time, reason} appended to result.failures > advice with the whole list
    Advice action: retry_same | retry_other_model | stop_and_ask; agent_id, when given, must be the agent that holds the task
    """
    def record_failure(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] not in FAILABLE_STATUSES:
            return _wrong_status_refusal("not_failable", task)
        if _is_other_agent(task, agent_id):
            return _not_owner_refusal(task, agent_id)
        failures = _failures_of(task) + [{"time": now_text(), "reason": reason}]
        task.update({"status": STATUS_FAILED, "lease_until": None, "attempts": task["attempts"] + 1,
                     "result": {"summary": reason, "paths": [], "failures": failures}})
        task["metrics"]["ended"] = now_text()
        return None

    outcome = _change_one_task(run, task_id, record_failure)
    if isinstance(outcome, Refusal):
        return outcome
    _record_metric(run, metrics.EVENT_FAIL, outcome)
    return {"action": retry_policy.action_after(outcome["attempts"]), "attempts": outcome["attempts"],
            "task_id": task_id, "reason": reason, "failures": outcome["result"]["failures"]}


def mark_interrupted(run: Path, task_id: str, resume: dict,
                     is_expired_lease_required: bool = False) -> Union[Task, Refusal]:
    """The worker is gone or the work was sent back: task > interrupted with the resume record for the next worker
    is_expired_lease_required: the reaper's guard, checked under the lock: the task is still held (claimed or running) and its lease has passed;
    that interruption also counts as an attempt, so a task whose workers keep getting lost ends in the retry cap
    """
    unknown_keys = sorted(key for key in resume if key not in RESUME_KEYS) if isinstance(resume, dict) else ["resume"]
    if unknown_keys:
        return Refusal("bad_resume", {"keys": unknown_keys})

    def interrupt(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] not in INTERRUPTIBLE_STATUSES:
            return _wrong_status_refusal("not_interruptible", task)
        if is_expired_lease_required and not _is_lease_expired(task):
            return _lease_not_expired_refusal(task)
        task.update({"status": STATUS_INTERRUPTED, "lease_until": None})
        if is_expired_lease_required:
            task["attempts"] += 1
        task["resume"] = {key: resume.get(key) for key in RESUME_KEYS}
        task["metrics"]["ended"] = now_text()
        return None

    outcome = _change_one_task(run, task_id, interrupt)
    _record_metric(run, metrics.EVENT_INTERRUPTED, outcome)
    return outcome


def extend_expired_lease(run: Path, task_id: str, lease_minutes: float) -> Union[Task, Refusal]:
    """The reaper found the worker alive: an expired lease of a held task is renewed, the status stays as it is
    A lease that is not expired (the worker's own heartbeat came first) is left alone
    """
    if not is_valid_lease_minutes(lease_minutes):
        return bad_lease_refusal(lease_minutes)

    def renew(task: Task, tasks: list) -> Optional[Refusal]:
        if not _is_lease_expired(task):
            return _lease_not_expired_refusal(task)
        task["lease_until"] = lease_end_text(lease_minutes)
        return None

    return _change_one_task(run, task_id, renew)


def record_route_reason(run: Path, task_id: str, reason: str,
                        retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY, worker_ref: Optional[str] = None) -> Union[Task, Refusal]:
    """Keep dispatch's one-line reason and time on the task (claim clears the time); the status stays as it is
    worker_ref: the open session the task was handed to (kept so the next dispatch skips it while the task is open)
    Refused like claim when no worker could take the task any more, so a dispatch that lost the race writes nothing
    """
    def keep_reason(task: Task, tasks: list) -> Optional[Refusal]:
        refusal = run_closed_refusal(run) or _dispatch_refusal(task, tasks, retry_policy)
        if refusal:
            return refusal
        task.update({"route_reason": reason, "dispatched_at": now_text()})
        if worker_ref:
            task["worker_ref"] = worker_ref
        else:
            task.pop("worker_ref", None)
        return None

    return _change_one_task(run, task_id, keep_reason)


def run_closed_refusal(run: Path) -> Optional[Refusal]:
    """run_closed once run.json records the end of the run: add, claim and dispatch stop there
    Called under the ledger lock by the changes, and close holds that lock while it marks the run, so none slips in between
    """
    closed_at = store.closed_at_of(run)
    return Refusal("run_closed", {"run_id": Path(run).name, "closed_at": closed_at}) if closed_at else None


# Reading

@contextlib.contextmanager
def locked_tasks(run: Path) -> Iterator[list]:
    """Copies of every task, read with the ledger lock held until the block ends (nothing is claimed or added meanwhile)
    Ledger functions take the same lock, so none may be called inside the block
    """
    ledger_path = Path(run) / store.LEDGER_FILE_NAME
    with store.locked(ledger_path):
        yield copy.deepcopy(_tasks_of(store.read_json(ledger_path, store.new_ledger()), ledger_path))


def get_task(run: Path, task_id: str) -> Union[Task, Refusal]:
    """A copy of the task, or unknown_task; read under the lock"""
    def find(tasks: list) -> Union[Task, Refusal]:
        task = next((candidate for candidate in tasks if candidate.get("id") == task_id), None)
        return Refusal("unknown_task", {"task_id": task_id}) if task is None else copy.deepcopy(task)

    return _read_tasks(run, find)


def list_tasks(run: Path) -> list:
    """Every task, oldest first (copies); read under the lock"""
    return _read_tasks(run, copy.deepcopy)


def dispatchable_task(run: Path, task_id: str, retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY) -> Union[Task, Refusal]:
    """The task (a copy) when a worker could claim it now: status, dependencies, files in use; else why not
    Read under the lock; nothing is written
    """
    def find_dispatchable(tasks: list) -> Union[Task, Refusal]:
        task = next((candidate for candidate in tasks if candidate.get("id") == task_id), None)
        if task is None:
            return Refusal("unknown_task", {"task_id": task_id})
        return _dispatch_refusal(task, tasks, retry_policy) or copy.deepcopy(task)

    return _read_tasks(run, find_dispatchable)


def ready_tasks(run: Path, retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY) -> list:
    """Tasks a worker can take now: claimable status and every dependency verified (files in use are checked at claim)
    Read under the lock, so a writer never replaces the file while this reads it (Windows refuses that)
    """
    def pick_ready(tasks: list) -> list:
        return [copy.deepcopy(task) for task in tasks
                if _claim_status_refusal(task, retry_policy) is None and _pending_dependency_refusal(task, tasks) is None]

    return _read_tasks(run, pick_ready)


def status_counts(run: Path) -> dict:
    """Task count per status (only statuses that occur); read under the lock"""
    def count(tasks: list) -> dict:
        counts: dict = {}
        for task in tasks:
            counts[task["status"]] = counts.get(task["status"], 0) + 1
        return counts

    return _read_tasks(run, count)


def count_pending_dispatches(run: Path, within_minutes: float, except_task_id: Optional[str] = None) -> int:
    """Tasks dispatched in the last within_minutes that no worker has claimed yet (the worker is starting up)
    except_task_id: the task being dispatched again does not count against itself; read under the lock
    """
    def count(tasks: list) -> int:
        return sum(1 for task in tasks
                   if task["id"] != except_task_id and task["status"] in CLAIMABLE_STATUSES
                   and is_within_minutes(task.get("dispatched_at"), within_minutes))

    return _read_tasks(run, count)


def busy_worker_refs(run: Path, except_task_id: Optional[str] = None) -> set:
    """Open sessions holding a task: handed and claimed or running, or handed and not claimed yet (claim clears dispatched_at)
    except_task_id: the task being dispatched again does not hold its own tab
    """
    def collect(tasks: list) -> set:
        return {task["worker_ref"] for task in tasks if task.get("worker_ref") and task["id"] != except_task_id and (
            task["status"] in ACTIVE_STATUSES or (task["status"] in CLAIMABLE_STATUSES and task.get("dispatched_at")))}

    return _read_tasks(run, collect)


# Checks shared by claim, ready_tasks and dispatch

def _claim_status_refusal(task: Task, retry_policy: RetryPolicy) -> Optional[Refusal]:
    if task["status"] in ACTIVE_STATUSES:
        return Refusal("already_claimed", {"task_id": task["id"], "owner_role": task["owner_role"],
                                           "agent_id": task["agent_id"]})
    if task["status"] not in CLAIMABLE_STATUSES:
        return _wrong_status_refusal("not_claimable", task)
    if task["status"] in ATTEMPT_COUNTED_STATUSES and retry_policy.has_stopped_after(task["attempts"]):
        return Refusal("retries_exhausted", {"task_id": task["id"], "attempts": task["attempts"]})
    return None


def _pending_dependency_refusal(task: Task, tasks: list) -> Optional[Refusal]:
    status_by_id = {other["id"]: other["status"] for other in tasks}
    pending = [dependency for dependency in task["depends_on"] if status_by_id.get(dependency) != STATUS_VERIFIED]
    return Refusal("dependencies_pending", {"task_id": task["id"], "pending": pending}) if pending else None


def _scope_overlap_refusal(task: Task, tasks: list) -> Optional[Refusal]:
    conflicts = [other["id"] for other in tasks
                 if other["id"] != task["id"] and other["status"] in ACTIVE_STATUSES
                 and scopes_overlap(task["scope"], other["scope"])]
    return Refusal("scope_overlap", {"task_id": task["id"], "conflicts": conflicts}) if conflicts else None


def _dispatch_refusal(task: Task, tasks: list, retry_policy: RetryPolicy) -> Optional[Refusal]:
    """What claim would check before a worker takes the task: status, then dependencies, then files in use"""
    return (_claim_status_refusal(task, retry_policy) or _pending_dependency_refusal(task, tasks)
            or _scope_overlap_refusal(task, tasks))


def _wrong_status_refusal(code: str, task: Task) -> Refusal:
    return Refusal(code, {"task_id": task["id"], "status": task["status"]})


def _is_lease_expired(task: Task) -> bool:
    """A held task (claimed or running) whose lease time has passed"""
    return task["status"] in ACTIVE_STATUSES and has_passed(task.get("lease_until"))


def _lease_not_expired_refusal(task: Task) -> Refusal:
    return Refusal("lease_not_expired", {"task_id": task["id"], "status": task["status"], "lease_until": task.get("lease_until")})


def _is_other_agent(task: Task, agent_id: Optional[str]) -> bool:
    """A caller that names itself must be the task's agent (no name given = not checked)"""
    return agent_id is not None and agent_id != task["agent_id"]


def _not_owner_refusal(task: Task, caller_agent_id: str) -> Refusal:
    return Refusal("not_owner", {"task_id": task["id"], "owner_agent_id": task["agent_id"],
                                 "caller_agent_id": caller_agent_id})


# Metrics

def _record_metric(run: Path, event_name: str, outcome: Union[Task, Refusal]) -> None:
    """Log a change that went through with the task's attempts so far, after the ledger lock is released (best effort; a refusal logs nothing)"""
    if not isinstance(outcome, Refusal):
        metrics.record_run_event(run, event_name, outcome, attempts=outcome["attempts"])


# File access under the lock

def _change_tasks(run: Path, change: Callable[[list], object]) -> object:
    """Lock > read > change(tasks) > write; a Refusal from change leaves the file untouched"""
    ledger_path = Path(run) / store.LEDGER_FILE_NAME
    with store.locked(ledger_path):
        ledger = store.read_json(ledger_path, store.new_ledger())
        outcome = change(_tasks_of(ledger, ledger_path))
        if not isinstance(outcome, Refusal):
            store.write_json(ledger_path, ledger)
        return outcome


def _read_tasks(run: Path, read: Callable[[list], object]) -> object:
    """Read under the lock > read(tasks); the file is not written"""
    ledger_path = Path(run) / store.LEDGER_FILE_NAME
    return read(_tasks_of(store.read_json_locked(ledger_path, store.new_ledger()), ledger_path))


def _change_one_task(run: Path, task_id: str, change: Callable[[Task, list], Optional[Refusal]]) -> Union[Task, Refusal]:
    """Find the task > change(task, tasks) returns a Refusal or None > the updated task"""
    def apply_to_task(tasks: list) -> Union[Task, Refusal]:
        task = next((candidate for candidate in tasks if candidate.get("id") == task_id), None)
        if task is None:
            return Refusal("unknown_task", {"task_id": task_id})
        return change(task, tasks) or copy.deepcopy(task)

    return _change_tasks(run, apply_to_task)


def _tasks_of(ledger: dict, ledger_path: Path) -> list:
    tasks = ledger.setdefault("tasks", [])
    if not isinstance(tasks, list) or not all(isinstance(task, dict) for task in tasks):
        raise store.StoreError(f"{ledger_path} does not hold a list of task objects under 'tasks'")
    return tasks


# Task records

def _new_task(task_id: str, title: str, kind: str, scope: list, depends_on: list) -> Task:
    return {"id": task_id, "title": title, "kind": kind, "scope": scope, "depends_on": depends_on,
            "status": STATUS_TODO, "owner_role": None, "agent_id": None, "runtime": None, "profile": None,
            "model": None, "lease_until": None, "attempts": 0,
            "result": {"summary": None, "paths": [], "failures": []},
            "resume": {key: None for key in RESUME_KEYS}, "route_reason": None, "dispatched_at": None,
            "metrics": {"started": None, "ended": None}}


def _failures_of(task: Task) -> list:
    """Failure reasons so far ({time, reason}, oldest first), kept across retries and reports"""
    result = task.get("result")
    failures = result.get("failures") if isinstance(result, dict) else None
    return list(failures) if isinstance(failures, list) else []


def _next_task_id(tasks: list) -> str:
    highest_number = 0
    for task in tasks:
        match = TASK_ID_PATTERN.fullmatch(str(task.get("id", "")))
        if match:
            highest_number = max(highest_number, int(match.group(1)))
    return f"t{highest_number + 1}"


# Values

def _is_list_of_text(values) -> bool:
    return isinstance(values, (list, tuple)) and all(isinstance(entry, str) for entry in values)
