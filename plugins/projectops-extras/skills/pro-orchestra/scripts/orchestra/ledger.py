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

from . import agent_ids, points, checkpoints, groups, metrics, overlap, roster, store
from .defaults import DEFAULTS, REVIEW_KINDS
from .leases import bad_lease_refusal, has_passed, is_valid_lease_minutes, is_within_minutes, lease_end_text, now_text
from .refusal import Refusal
from .scopes import is_valid_scope
from . import task_clock
from .statuses import (HELD_STATUSES, STATUS_DESIGNED, STATUS_SPLIT, ACTIVE_STATUSES, ATTEMPT_COUNTED_STATUSES, CLAIMABLE_STATUSES, FAILABLE_STATUSES, INTERRUPTIBLE_STATUSES,
                       STATUS_CANCELLED, CLOSED_DONE, STATUS_CLAIMED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_REPORTED, STATUS_RUNNING, STATUS_TODO,
                       STATUS_VERIFIED)

# A task is a plain dict (the ledger.json record); a request the ledger declines is a Refusal
Task = dict

# fail > what to do next
ACTION_RETRY_SAME = "retry_same"
ACTION_RETRY_OTHER_MODEL = "retry_other_model"
ACTION_STOP_AND_ASK = "stop_and_ask"

# resume record keys (a worker continues from these instead of restarting)
RESUME_KEYS = ("transcript", "worktree", "diff_ref", "checkpoint")
# Optional task keys that say where and on what a worker runs: machine (absent: this computer), repo (the worker's repository when
# it is not the run's), commit (a worker on a fresh clone of it), branch (it may push there), checks ({name, command}), order (text beyond the title)
WORK_KEYS = ("machine", "repo", "commit", "branch", "checks", "order", "issue", "more_issues", "minutes", "step", "command")
# Keys of one attempt, gone when a worker takes the task: bad replies so far, when its machine stopped answering
ATTEMPT_KEYS = ("bad_replies", "unreachable_since")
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
        valid_kinds: Optional[Collection[str]] = None, work: Optional[dict] = None) -> Union[Task, Refusal]:
    """New todo task with the next id (t1, t2, ...): check title, kind, scope > check dependencies > append
    work: where and on what it runs when that is not simply here (WORK_KEYS), kept on the task as given
    """
    added = _add_tasks(run, title, kind, scope, depends_on, valid_kinds, [work or {}])
    return added if isinstance(added, Refusal) else added[0]


def add_group(run: Path, title: str, kind: str, scope: Sequence[str], depends_on: Sequence[str],
              valid_kinds: Optional[Collection[str]], work: dict, machine_names: Sequence[Optional[str]],
              missing_platforms: Sequence[str]) -> Union[list, Refusal]:
    """The same task once per machine (None: this computer) under one new group id; all are added or none"""
    works = [{**work, **({"machine": name} if name else {})} for name in machine_names]
    return _add_tasks(run, title, kind, scope, depends_on, valid_kinds, works, {"missing_platforms": list(missing_platforms)})


def _add_tasks(run: Path, title: str, kind: str, scope: Sequence[str], depends_on: Sequence[str],
               valid_kinds: Optional[Collection[str]], works: list, group: Optional[dict] = None) -> Union[list, Refusal]:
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

    def append_tasks(tasks: list) -> Union[list, Refusal]:
        closed_refusal = run_closed_refusal(run)
        if closed_refusal:
            return closed_refusal
        missing = [dependency for dependency in wanted_dependencies if not groups.is_known_dependency(dependency, tasks)]
        if missing:
            return Refusal("unknown_dependency", {"missing": missing})
        group_fields = {"group": {"id": groups.next_group_id(tasks), **group}} if group is not None else {}
        added = []
        for work in works:
            task = _new_task(_next_task_id(tasks), title.strip(), kind, [entry.strip() for entry in scope], wanted_dependencies)
            task.update({**{key: work[key] for key in WORK_KEYS if work.get(key)}, **group_fields, "added_at": now_text()})
            tasks.append(task)
            added.append(copy.deepcopy(task))
        return added

    return _change_tasks(run, append_tasks)


def set_priority(run: Path, task_id: str, level: str) -> Union[Task, Refusal]:
    """The level is checked by priority.set_level; a task in any state takes it"""
    def change(task: Task, tasks: list) -> Optional[Refusal]:
        task["priority"] = level
        return None

    return _change_one_task(run, task_id, change)


def set_dispatch_marks(run: Path, task_id: str, is_held: Optional[bool] = None,
                       locks: Optional[Sequence[str]] = None) -> Union[Task, Refusal]:
    """What auto_next looks at: held (the lead keeps it back) and the locks the work needs; None leaves a mark as it is"""
    def change(task: Task, tasks: list) -> Optional[Refusal]:
        if is_held is not None:
            task["held"] = is_held
        if locks:
            task["locks"] = list(dict.fromkeys(locks))
        return None

    return _change_one_task(run, task_id, change)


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

    agent_worktrees = {} if allow_overlap else overlap.registered_worktrees(run)

    def take(task: Task, tasks: list) -> Optional[Refusal]:
        refusal = (run_closed_refusal(run) or _claim_status_refusal(task, retry_policy)
                   or _pending_dependency_refusal(task, tasks)
                   or (None if allow_overlap else _scope_overlap_refusal(task, tasks, agent_id, agent_worktrees))
                   or checkpoints.unsafe_task_id_refusal(task["id"]))
        if refusal:
            return refusal
        if session_id is not None:
            # Lock order: ledger (held here), then roster (taken inside bind_session); roster code never takes the ledger lock
            binding = roster.bind_session(run, session_id, agent_id,
                                          {"role": role, "runtime": runtime, "profile": profile})
            if isinstance(binding, Refusal):
                return binding
        if task.get("agent_id") and task["agent_id"] != agent_id:
            # A new worker: its own count of returns; open points and their answers stay for its brief
            task["rounds"] = 0
            task.pop("sent", None)
        task.setdefault("first_claimed_at", now_text())
        task_clock.start(task, lease_minutes)
        task.update({"status": STATUS_CLAIMED, "owner_role": role, "agent_id": agent_id, "runtime": runtime,
                     "profile": profile, "model": model, "lease_until": lease_end_text(lease_minutes),
                     "dispatched_at": None})
        _forget_attempt(task)
        task.pop("limit_stop", None)
        task.pop("handed_to", None)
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
              agent_id: Optional[str] = None, step: Optional[str] = None) -> Union[Task, Refusal]:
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
        if step and step.strip():
            task["last_step"] = step.strip()
        task_clock.beat(task, lease_minutes)
        task.update({"status": STATUS_RUNNING, "lease_until": lease_end_text(lease_minutes), "last_seen": now_text()})
        return None

    return _change_one_task(run, task_id, renew)


def report(run: Path, task_id: str, summary: str, paths: Sequence[str],
           agent_id: Optional[str] = None, reply: Optional[dict] = None, answers: Optional[str] = None,
           files: Sequence[str] = (), is_design_required: bool = False) -> Union[Task, Refusal]:
    """Worker hands in the result: active > reported with summary and file paths, lease released
    reply: the checked reply block of a worker that works on a fixed commit; such a task is not reported without one
    Earlier failure reasons stay in result.failures; agent_id, when given, must be the agent that holds the task
    """
    def hand_in(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] not in ACTIVE_STATUSES:
            return _wrong_status_refusal("not_active", task)
        if _is_other_agent(task, agent_id):
            return _not_owner_refusal(task, agent_id)
        if task.get("commit") and reply is None:
            return Refusal("reply_required", {"task_id": task["id"]})
        if is_design_required and not (task.get("design") or {}).get("approved_at"):
            return Refusal("design_first", {"task_id": task["id"], "kind": task["kind"]})
        refusal = None if reply is not None else points.answer(task, answers)
        if refusal:
            return refusal
        task_clock.stop(task)
        _forget_attempt(task)
        task.update({"status": STATUS_REPORTED, "lease_until": None,
                     "result": {"summary": summary, "paths": list(paths), "failures": _failures_of(task)}})
        if reply is not None:
            task["result"]["reply"] = reply
        if files:
            task["result"]["files"] = list(files)
        task["metrics"]["ended"] = now_text()
        return None

    outcome = _change_one_task(run, task_id, hand_in)
    _record_metric(run, metrics.EVENT_REPORT, outcome)
    return outcome


def add_device_wait(run: Path, agent_id: str, seconds: float) -> None:
    """A lock wait ended: its time belongs to the task the agent works on"""
    def add(tasks: list) -> None:
        for task in tasks:
            if task.get("agent_id") == agent_id and task.get("status") in ACTIVE_STATUSES:
                task["device_wait_seconds"] = round(task.get("device_wait_seconds", 0) + seconds, 1)

    _change_tasks(run, add)


def count_bad_reply(run: Path, task_id: str) -> int:
    """One more unusable reply of the worker that holds the task; how many that makes (0: no such task)"""
    def count(task: Task, tasks: list) -> None:
        task["bad_replies"] = task.get("bad_replies", 0) + 1

    outcome = _change_one_task(run, task_id, count)
    return 0 if isinstance(outcome, Refusal) else outcome["bad_replies"]


def mark_unreachable(run: Path, task_id: str) -> Union[Task, Refusal]:
    """The machine of the task's worker does not answer: the task stays held, only the time is noted (an attempt is not counted)"""
    def mark(task: Task, tasks: list) -> Optional[Refusal]:
        if not _is_lease_expired(task):
            return _lease_not_expired_refusal(task)
        task.setdefault("unreachable_since", now_text())
        return None

    return _change_one_task(run, task_id, mark)


def start_command(run: Path, task_id: str) -> Union[Task, Refusal]:
    """A step the CLI runs itself: todo > running, held by no agent and by no lease (its job ends it)"""
    def begin(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] != STATUS_TODO:
            return _wrong_status_refusal("not_dispatchable", task)
        task.update({"status": STATUS_RUNNING, "lease_until": None})
        task["metrics"]["started"] = now_text()
        return None

    return _change_one_task(run, task_id, begin)


def end_command(run: Path, task_id: str, is_passed: bool, log: str, exit_code: int) -> Union[Task, Refusal]:
    """Exit 0 verifies the step; anything else puts it back to todo with the failure kept"""
    def end(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] != STATUS_RUNNING:
            return _wrong_status_refusal("not_active", task)
        result = {"summary": f"command ended with exit code {exit_code}", "paths": [log], "failures": _failures_of(task)}
        if not is_passed:
            result["failures"] = [*result["failures"], {"time": now_text(), "reason": f"exit code {exit_code}, log {log}"}]
            task["attempts"] += 1
        task.update({"status": STATUS_VERIFIED if is_passed else STATUS_TODO, "result": result})
        task["metrics"]["ended"] = now_text()
        return None

    return _change_one_task(run, task_id, end)


def verify(run: Path, task_id: str, proof: Optional[dict] = None) -> Union[Task, Refusal]:
    """Lead accepts a reported task: reported > verified (its dependants become ready); a blocked worker did no job to accept"""
    def accept(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] != STATUS_REPORTED:
            return _wrong_status_refusal("not_reported", task)
        if groups.is_blocked(task):
            return Refusal("blocked_reply", {"task_id": task["id"]})
        task["status"] = STATUS_VERIFIED
        if proof:
            task["proof"] = proof
        return None

    outcome = _change_one_task(run, task_id, accept)
    _record_metric(run, metrics.EVENT_VERIFY, outcome)
    return outcome


def close_task(run: Path, task_id: str, closed_as: str, reason: str, closed_by: Optional[str],
               taken_by: Optional[str] = None) -> Union[Task, Refusal]:
    """Lead ends a task no report will come for: done > verified, superseded or cancelled > cancelled
    A task whose worker still holds a live lease is refused (stop it first)
    """
    def close(task: Task, tasks: list) -> Optional[Refusal]:
        if task["status"] in (STATUS_VERIFIED, STATUS_CANCELLED):
            return _wrong_status_refusal("already_closed", task)
        if task["status"] in ACTIVE_STATUSES and task.get("lease_until") and not has_passed(task["lease_until"]):
            return Refusal("task_still_held", {"task_id": task["id"], "agent_id": task.get("agent_id"),
                                               "lease_until": task["lease_until"]})
        if taken_by and not any(other.get("id") == taken_by and other is not task for other in tasks):
            return Refusal("unknown_task", {"task_id": taken_by})
        task["closed"] = {"as": closed_as, "reason": reason, "closed_by": closed_by, "taken_by": taken_by,
                          "from_status": task["status"], "at": now_text()}
        task["status"] = STATUS_VERIFIED if closed_as == CLOSED_DONE else STATUS_CANCELLED
        task["lease_until"] = None
        return None

    return _change_one_task(run, task_id, close)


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
        task_clock.stop(task)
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
                     is_expired_lease_required: bool = False, is_lost_worker: bool = False) -> Union[Task, Refusal]:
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
        task_clock.stop(task)
        task.update({"status": STATUS_INTERRUPTED, "lease_until": None})
        if is_expired_lease_required or is_lost_worker:
            task["attempts"] += 1
        task["resume"] = {key: resume.get(key) for key in RESUME_KEYS}
        task["metrics"]["ended"] = now_text()
        return None

    outcome = _change_one_task(run, task_id, interrupt)
    _record_metric(run, metrics.EVENT_INTERRUPTED, outcome)
    return outcome


def mark_handed(run: Path, task_id: str, agent_id: str) -> None:
    """handover --task started this worker for it: no second one until it claims"""
    def change(task: Task, tasks: list) -> Optional[Refusal]:
        task["handed_to"] = agent_id
        return None

    _change_one_task(run, task_id, change)


def mark_limit_stop(run: Path, task_id: str, profile: str, resets_at: Optional[float]) -> Union[Task, Refusal]:
    """Note that the task stands because its worker's account is full (not a crash); a new claim clears it"""
    def note(task: Task, tasks: list) -> Optional[Refusal]:
        task["limit_stop"] = {"profile": profile, "resets_at": resets_at, "time": now_text()}
        return None

    return _change_one_task(run, task_id, note)


def extend_expired_lease(run: Path, task_id: str, lease_minutes: float) -> Union[Task, Refusal]:
    """The reaper found the worker alive: an expired lease of a held task is renewed, the status stays as it is
    A lease that is not expired (the worker's own heartbeat came first) is left alone
    """
    if not is_valid_lease_minutes(lease_minutes):
        return bad_lease_refusal(lease_minutes)

    def renew(task: Task, tasks: list) -> Optional[Refusal]:
        if not _is_lease_expired(task):
            return _lease_not_expired_refusal(task)
        task.pop("unreachable_since", None)
        task["lease_until"] = lease_end_text(lease_minutes)
        return None

    return _change_one_task(run, task_id, renew)


def mark_over_limit(run: Path, task_id: str) -> Union[Task, Refusal]:
    """Keep when the task first passed its minutes"""
    def mark(task: Task, tasks: list) -> None:
        task.setdefault("over_limit_at", now_text())

    return _change_one_task(run, task_id, mark)


def record_route_reason(run: Path, task_id: str, reason: str,
                        retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY, worker_ref: Optional[str] = None,
                        machine_ref: Optional[str] = None, placed: Optional[dict] = None,
                        allow_overlap: bool = False, agent_id: Optional[str] = None) -> Union[Task, Refusal]:
    """Keep dispatch's one-line reason and time on the task (claim clears the time); the status stays as it is
    worker_ref: the open session the task was handed to (kept so the next dispatch skips it while the task is open)
    machine_ref: the runtime's id of the machine the worker starts on (its name may be given to another machine later)
    Refused like claim when no worker could take the task any more, so a dispatch that lost the race writes nothing
    allow_overlap, agent_id: as in dispatchable_task
    """
    agent_worktrees = overlap.registered_worktrees(run) if agent_id and not allow_overlap else {}

    def keep_reason(task: Task, tasks: list) -> Optional[Refusal]:
        refusal = run_closed_refusal(run) or _dispatch_refusal(task, tasks, retry_policy, allow_overlap, agent_id, agent_worktrees)
        if refusal:
            return refusal
        task.update({"route_reason": reason, "dispatched_at": now_text(), **(placed or {})})
        if worker_ref:
            task["worker_ref"] = worker_ref
        else:
            task.pop("worker_ref", None)
        if machine_ref:
            task["machine_ref"] = machine_ref
        return None

    return _change_one_task(run, task_id, keep_reason)


# A dispatched task still unclaimed after this long counts as not started
UNSTARTED_MINUTES = 5


def unstarted_tasks(run: Path) -> list:
    """Ids of tasks a dispatch was made for that no worker claimed (claim clears dispatched_at)"""
    return [task["id"] for task in list_tasks(run)
            if task["status"] in CLAIMABLE_STATUSES and task.get("dispatched_at")
            and not is_within_minutes(task["dispatched_at"], UNSTARTED_MINUTES)]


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


def dispatchable_task(run: Path, task_id: str, retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY,
                     allow_overlap: bool = False, agent_id: Optional[str] = None) -> Union[Task, Refusal]:
    """The task (a copy) when a worker could claim it now: status, dependencies, files in use; else why not
    allow_overlap: files in use do not count (claim --allow-overlap); agent_id: the session the task goes to, if chosen
    Read under the lock; nothing is written
    """
    agent_worktrees = overlap.registered_worktrees(run) if agent_id and not allow_overlap else {}

    def find_dispatchable(tasks: list) -> Union[Task, Refusal]:
        task = next((candidate for candidate in tasks if candidate.get("id") == task_id), None)
        if task is None:
            return Refusal("unknown_task", {"task_id": task_id})
        return _dispatch_refusal(task, tasks, retry_policy, allow_overlap, agent_id, agent_worktrees) or copy.deepcopy(task)

    return _read_tasks(run, find_dispatchable)


def ready_tasks(run: Path, retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY) -> list:
    """Tasks a worker can take now: claimable status and every dependency verified (files in use are checked at claim)
    Read under the lock, so a writer never replaces the file while this reads it (Windows refuses that)
    """
    def pick_ready(tasks: list) -> list:
        from . import priority  # it imports this module

        ready = [copy.deepcopy(task) for task in tasks
                 if _claim_status_refusal(task, retry_policy) is None and _pending_dependency_refusal(task, tasks) is None]
        return sorted(ready, key=priority.rank)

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
            task["status"] in HELD_STATUSES or (task["status"] in CLAIMABLE_STATUSES and task.get("dispatched_at")))}

    return _read_tasks(run, collect)


# Checks shared by claim, ready_tasks and dispatch

def _claim_status_refusal(task: Task, retry_policy: RetryPolicy) -> Optional[Refusal]:
    if task["status"] in HELD_STATUSES:
        return Refusal("already_claimed", {"task_id": task["id"], "owner_role": task["owner_role"],
                                           "agent_id": task["agent_id"]})
    if task["status"] not in CLAIMABLE_STATUSES:
        return _wrong_status_refusal("not_claimable", task)
    if task["status"] in ATTEMPT_COUNTED_STATUSES and retry_policy.has_stopped_after(task["attempts"]):
        return Refusal("retries_exhausted", {"task_id": task["id"], "attempts": task["attempts"]})
    return None


def _pending_dependency_refusal(task: Task, tasks: list) -> Optional[Refusal]:
    is_review = task["kind"] in REVIEW_KINDS
    pending = [dependency for dependency in task["depends_on"] if not groups.is_dependency_met(dependency, tasks, is_review)]
    return Refusal("dependencies_pending", {"task_id": task["id"], "pending": pending}) if pending else None


def _scope_overlap_refusal(task: Task, tasks: list, agent_id: Optional[str] = None,
                           agent_worktrees: Optional[dict] = None) -> Optional[Refusal]:
    """Two held tasks must not change the same files, on whatever machine (exemptions: overlap.conflicting_task_ids)"""
    conflicts = overlap.conflicting_task_ids(task, tasks, agent_id, agent_worktrees)
    return Refusal("scope_overlap", {"task_id": task["id"], "conflicts": conflicts}) if conflicts else None


def _forget_attempt(task: Task) -> None:
    for key in ATTEMPT_KEYS:
        task.pop(key, None)


def _dispatch_refusal(task: Task, tasks: list, retry_policy: RetryPolicy, allow_overlap: bool = False,
                      agent_id: Optional[str] = None, agent_worktrees: Optional[dict] = None) -> Optional[Refusal]:
    """What claim would check before a worker takes the task: status, then dependencies, then files in use (unless allowed)"""
    return (_claim_status_refusal(task, retry_policy) or _pending_dependency_refusal(task, tasks)
            or (None if allow_overlap else _scope_overlap_refusal(task, tasks, agent_id, agent_worktrees)))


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
    for task in tasks:
        for key in ("agent_id", "worker_ref"):
            if task.get(key):
                task[key] = agent_ids.expand(task[key])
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


# For the lead's decisions (review.py): the same lock and file rules
change_task = _change_one_task
change_tasks = _change_tasks
new_task = _new_task
next_task_id = _next_task_id
