"""Reaper: an expired lease > ask the runtime > interrupt a lost worker's task with a resume record, renew a living one
Two phases: plan lists the status calls to make and changes nothing; apply takes the answers (alive | gone | unreachable) and acts
Answers applied a second time change nothing: the agents are not expired any more
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from . import ledger, machines, metrics, observations, orphans, roster, runtimes
from .checkpoints import checkpoint_reference
from .defaults import DEFAULTS
from .brief import one_line
from .leases import bad_lease_refusal, has_passed, is_valid_lease_minutes, lease_end_text
from .ledger import DEFAULT_RETRY_POLICY, RetryPolicy
from .refusal import Refusal
from .session_transcript import find_transcript

ACTION_INTERRUPTED = "interrupted"
ACTION_RENEWED = "renewed"
ACTION_RETIRED = "retired"
ACTION_SKIPPED = "skipped"
ACTION_UNREACHABLE = "unreachable"
# Actions reap counts, in the order the answer lists them
COUNTED_ACTIONS = (ACTION_INTERRUPTED, ACTION_RENEWED, ACTION_UNREACHABLE, orphans.ACTION_ADOPTED, orphans.ACTION_STOP_ORPHAN,
                   orphans.ACTION_KEPT_ORPHAN, orphans.ACTION_ENDED_WITH_PARENT, ACTION_SKIPPED)
# Why an observation changed nothing
REASON_NOT_EXPIRED = "not_expired"
REASON_HOLDS_LIVE_TASK = "holds_live_task"
# A worker on another machine cannot be asked from here, so the plain word "alive" is not proof
REASON_RAW_ANSWER_NEEDED = "raw_answer_needed"
# What the next worker compares against when the task records no base commit
DEFAULT_DIFF_BASE = "HEAD"
# A recorded base commit is used only when it is a plain revision (no space, quote or shell character); it ends up in a command
SAFE_DIFF_BASE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/~^@-]{0,99}")


@dataclass(frozen=True)
class Check:
    """One agent whose lease ran out: the status call that tells whether it lives (None when its runtime is unknown)"""
    agent_id: str
    runtime: Optional[str]
    parent: Optional[str]
    task_ids: tuple
    status_call: Optional[dict]
    machine: Optional[str] = None

    def to_dict(self) -> dict:
        return {"agent_id": self.agent_id, "runtime": self.runtime, "parent": self.parent,
                "task_ids": list(self.task_ids), "status_call": self.status_call,
                **({"machine": self.machine} if self.machine else {})}


@dataclass(frozen=True)
class ReapPolicy:
    """orphans: adopt | stop (reap.orphans); lease_minutes: the new lease of an agent found alive (lease_minutes)
    retry_policy: turns the attempts of an interrupted task into the retry advice (retry_same | retry_other_model | stop_and_ask)
    """
    orphans: str = DEFAULTS["reap"]["orphans"]
    lease_minutes: float = DEFAULTS["lease_minutes"]
    retry_policy: RetryPolicy = DEFAULT_RETRY_POLICY


def plan(run: Path, now: Optional[datetime] = None) -> list:
    """Agents with an expired lease, each with the status call to make (nothing changes)
    Listed: an agent holding a task whose lease passed, or one whose own lease (agent register) passed while it holds no live task
    now: the clock to compare with (default the real time)
    """
    tasks = ledger.list_tasks(run)
    agents = roster.snapshot(run)["agents"]
    expired_task_ids: dict = {}
    agents_with_live_task = set()
    for task in tasks:
        if task["status"] not in ledger.ACTIVE_STATUSES or not task.get("agent_id"):
            continue
        if has_passed(task.get("lease_until"), now):
            expired_task_ids.setdefault(task["agent_id"], []).append(task["id"])
        else:
            agents_with_live_task.add(task["agent_id"])
    expired_agent_ids = [agent_id for agent_id, entry in agents.items()
                         if not entry.get("ended_at") and has_passed(entry.get("lease_until"), now)
                         and agent_id not in agents_with_live_task]
    last_task_by_agent = {task["agent_id"]: task for task in tasks if task.get("agent_id")}
    return [_check_of(agent_id, expired_task_ids.get(agent_id, []), agents.get(agent_id) or {},
                      last_task_by_agent.get(agent_id) or {})
            for agent_id in dict.fromkeys([*expired_task_ids, *expired_agent_ids])]


def apply(run: Path, observed: dict, policy: ReapPolicy = ReapPolicy()) -> Union[list, Refusal]:
    """Answers (agent id > alive | gone | unreachable) for the agents plan listed > one row per change, skip and orphan
    Checked first (bad_observed, bad_orphan_policy, bad_lease); an agent that is not expired now is skipped, so a worker that
    sent its own heartbeat meanwhile is left alone. Orphans of gone parents are settled last
    """
    checked = observations.check_observations(observed)
    if isinstance(checked, Refusal):
        return checked
    if policy.orphans not in orphans.ORPHAN_POLICIES:
        return Refusal("bad_orphan_policy", {"orphans": str(policy.orphans), "policies": list(orphans.ORPHAN_POLICIES)})
    if not is_valid_lease_minutes(policy.lease_minutes):
        return bad_lease_refusal(policy.lease_minutes)
    checks = {check.agent_id: check for check in plan(run)}
    from . import app_state  # it imports this module

    said_by_app = {**{agent_id: observations.ALIVE for agent_id in app_state.working_ids(run, checks)},
                   **{agent_id: observations.GONE for agent_id in app_state.ended_ids(run, checks)}}
    raw_ids = observations.raw_answer_ids(observed)
    results: list = []
    unlisted_ids: list = []
    # What the app itself says wins over the caller's word, and needs no word at all
    for agent_id, answer in {**checked, **said_by_app}.items():
        check = checks.get(agent_id)
        if check is None:
            unlisted_ids.append(agent_id)
        elif answer == observations.ALIVE and check.machine and agent_id not in raw_ids and agent_id not in said_by_app:
            results.append(_skipped_row(agent_id, REASON_RAW_ANSWER_NEEDED))
        elif answer == observations.GONE:
            results += _interrupt_lost_agent(run, check, policy)
        elif answer == observations.UNREACHABLE:
            results.append(_keep_unreachable_agent(run, check))
        else:
            results += _renew_living_agent(run, check, policy)
    results += _unlisted_rows(unlisted_ids)
    still_unknown_ids = {check.agent_id for check in plan(run)}
    results += orphans.settle(run, policy.orphans, still_unknown_ids)
    _record_reaped(run, results)
    return results


def count_actions(results: list) -> dict:
    """Rows per counted action (a capped row that stands for several carries its count)"""
    return {action: sum(row.get("count", 1) for row in results if row["action"] == action) for action in COUNTED_ACTIONS}


def resume_record(task: dict, agent: Optional[roster.AgentRef]) -> dict:
    """Where the next worker continues: the lost worker's transcript (recorded, else found by its session id) and worktree
    (null when unknown), the diff of its work against the base commit (a string for that worker to run, never run here), its checkpoint folder
    """
    transcript = (agent.transcript or find_transcript(agent.session_id, agent.profile)) if agent else None
    return {"transcript": transcript,
            "worktree": _text_or_none(task.get("worktree")) or (agent.worktree if agent else None),
            "diff_ref": f"git diff {_diff_base_of(task)}",
            "checkpoint": checkpoint_reference(task["id"])}


# Gone

def _interrupt_lost_agent(run: Path, check: Check, policy: ReapPolicy) -> list:
    """Its expired tasks > interrupted with the resume record, then the agent is retired unless it still holds a live task"""
    agent = roster.agent_by_id(run, check.agent_id)
    rows = [_interrupt_task(run, check.agent_id, task_id, agent, policy.retry_policy) for task_id in check.task_ids]
    holds_live_task = any(task["agent_id"] == check.agent_id and task["status"] in ledger.ACTIVE_STATUSES
                          for task in ledger.list_tasks(run))
    if holds_live_task:
        return rows + [_skipped_row(check.agent_id, REASON_HOLDS_LIVE_TASK)]
    return rows + ([{"action": ACTION_RETIRED, "agent_id": check.agent_id}] if roster.retire_agent(run, check.agent_id) else [])


def _interrupt_task(run: Path, agent_id: str, task_id: str, agent: Optional[roster.AgentRef],
                    retry_policy: RetryPolicy) -> dict:
    """The interruption counts as an attempt; retry_action is the advice for it (stop_and_ask: the retry cap is reached)"""
    task = ledger.get_task(run, task_id)
    outcome = task if isinstance(task, Refusal) else ledger.mark_interrupted(
        run, task_id, resume_record(task, agent), is_expired_lease_required=True)
    if isinstance(outcome, Refusal):
        return _skipped_row(agent_id, outcome.code, task_id)
    return {"action": ACTION_INTERRUPTED, "agent_id": agent_id, "task_id": task_id, "resume": outcome["resume"],
            "attempts": outcome["attempts"], "retry_action": retry_policy.action_after(outcome["attempts"])}


# Alive

def _renew_living_agent(run: Path, check: Check, policy: ReapPolicy) -> list:
    """Expired task leases and the agent's own lease are renewed; statuses stay as they are"""
    renewed_task_ids = [task_id for task_id in check.task_ids
                        if not isinstance(ledger.extend_expired_lease(run, task_id, policy.lease_minutes), Refusal)]
    is_agent_lease_renewed = roster.renew_agent_lease(run, check.agent_id, lease_end_text(policy.lease_minutes))
    if not renewed_task_ids and not is_agent_lease_renewed:
        return [_skipped_row(check.agent_id, REASON_NOT_EXPIRED)]
    return [{"action": ACTION_RENEWED, "agent_id": check.agent_id, "task_ids": renewed_task_ids,
             "is_agent_lease_renewed": is_agent_lease_renewed, "lease_minutes": policy.lease_minutes}]


# Unreachable

def _keep_unreachable_agent(run: Path, check: Check) -> dict:
    """Nobody knows whether the worker lives: its tasks stay held and are asked about again at the next reap"""
    for task_id in check.task_ids:
        ledger.mark_unreachable(run, task_id)
    return {"action": ACTION_UNREACHABLE, "agent_id": check.agent_id, "machine": check.machine, "task_ids": list(check.task_ids)}


# Records

def _record_reaped(run: Path, results: list) -> None:
    """Metrics event with the counts of a pass that changed something (kept orphans, unreachable and skipped rows alone change nothing)"""
    counts = count_actions(results)
    changed_count = sum(count for action, count in counts.items() if action not in (ACTION_SKIPPED, ACTION_UNREACHABLE, orphans.ACTION_KEPT_ORPHAN))
    if changed_count:
        metrics.record_run_event(run, metrics.EVENT_REAPED, counts=counts)


def _check_of(agent_id: str, task_ids: list, entry: dict, task: dict) -> Check:
    """task: the agent's newest task, which names its machine and, for an agent that only claimed, its runtime"""
    runtime_name = entry.get("runtime") or task.get("runtime")
    arguments = machines.call_arguments(task)
    runtime = runtimes.get(runtime_name) if runtime_name else None
    # The runtime knows an in-process agent by the id its tool returned (runtime_ref), a session worker by its own id
    status_call = runtime.status_call(entry.get("runtime_ref") or agent_id, **arguments) if runtime and arguments is not None else None
    return Check(agent_id, runtime_name, entry.get("parent"), tuple(task_ids), status_call, task.get("machine"))


def _unlisted_rows(unlisted_ids: list) -> list:
    """Observed ids that are not expired or not known: a few rows with the id cut short, then one row that counts the rest
    The ids come from the caller, so neither their length nor their number reaches the answer
    """
    rows = [_skipped_row(one_line(agent_id, observations.NAME_MAX_CHARACTERS), REASON_NOT_EXPIRED)
            for agent_id in unlisted_ids[:observations.NAMES_SHOWN]]
    if len(unlisted_ids) > observations.NAMES_SHOWN:
        rows.append({**_skipped_row(None, REASON_NOT_EXPIRED), "count": len(unlisted_ids) - observations.NAMES_SHOWN})
    return rows


def _skipped_row(agent_id: Optional[str], reason: str, task_id: Optional[str] = None) -> dict:
    row = {"action": ACTION_SKIPPED, "agent_id": agent_id, "reason": reason}
    if task_id is not None:
        row["task_id"] = task_id
    return row


def _text_or_none(value) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def _diff_base_of(task: dict) -> str:
    base = task.get("base_commit")
    return base if isinstance(base, str) and SAFE_DIFF_BASE_PATTERN.fullmatch(base) else DEFAULT_DIFF_BASE
