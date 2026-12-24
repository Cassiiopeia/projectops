"""`watch --auto-next on`: a worker with nothing left to do gets the next ready task of the ledger

On for one run at a time. Called by the watcher at each look, at most one worker a look. Held tasks and tasks whose lock
is in use are left; model cap, accounts and overlap are checked by the same code as `dispatch --session`, and nobody is
given work on an account usage-guard does not say go for.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import (computer_locks, dispatch_commands, ledger, limit_signals, project, roster, runtimes, session_dispatch,
               statuses, stops, strings)
from .defaults import LEAD_ROLE_NAME
from .leases import is_within_minutes
from .run_context import RunContext

FINISHED_STATUSES = (statuses.STATUS_VERIFIED, statuses.STATUS_CANCELLED)
# A task just added is left alone this long: the lead is about to start a worker for it
NEW_TASK_GRACE_MINUTES = 10


def give(run: Path, root, setting: Optional[dict], read: dict) -> list:
    """One idle worker > one ready task > the run message; returns (agent, task id, text) entries, empty when nothing to do
    setting: the run's switch ({below_percent}), None when off
    """
    if setting is None or root is None or stops.is_stopped(run):
        return []
    ready = _open_tasks(run)
    if not ready:
        return []
    resting = set(setting.get("resting") or [])
    for agent in (agent for agent in _idle_workers(run) if agent.agent_id not in resting):
        if not _has_room(agent.profile, setting.get("below_percent"), read):
            continue
        context = RunContext(strings.Strings("en"), project.detect(Path(root)), run, run.name)
        for task in ready:
            answer = session_dispatch.assign(context, task, agent.agent_id, agent.role, agent.runtime,
                                             dispatch_commands._write_brief)
            if answer.get("ok"):
                message = session_dispatch.SESSION_MESSAGE_TEMPLATE.format(task_id=task["id"], path=answer["brief_path"])
                return [(agent, task["id"], message)]
    return []


def _open_tasks(run: Path) -> list:
    """Ready tasks of this computer that nobody holds back and whose locks are neither held nor waited for
    (a task just added is left to the lead)"""
    ready = [task for task in ledger.ready_tasks(run) if not task.get("machine") and not task.get("held")
             and not is_within_minutes(task.get("added_at"), NEW_TASK_GRACE_MINUTES)]
    if not any(task.get("locks") for task in ready):
        return ready
    in_use = {row["name"] for row in computer_locks.held() if not row["is_stale"]} | set(computer_locks.queues())
    return [task for task in ready if not in_use.intersection(task.get("locks") or [])]


def _has_room(alias: Optional[str], below_percent: Optional[float], read: dict) -> bool:
    """usage-guard says go and, with a threshold of its own, every account window is still below it"""
    if not limit_signals.is_account_free(alias):
        return False
    window = limit_signals.fullest(read["profiles"].get(alias, []))
    return below_percent is None or (window is not None and window["percent"] < below_percent)


def _idle_workers(run: Path) -> list:
    """Workers in their own session that finished every task they were given and are not running now"""
    tasks = ledger.list_tasks(run)
    busy = {task.get("agent_id") for task in tasks if task.get("status") not in FINISHED_STATUSES}
    done = {task.get("agent_id") for task in tasks if task.get("status") == statuses.STATUS_VERIFIED}
    idle = []
    for agent_id in sorted(done - busy - {None}):
        agent = roster.agent_by_id(run, agent_id)
        runtime = runtimes.get(agent.runtime or "") if agent else None
        if agent is None or agent.role == LEAD_ROLE_NAME or runtime is None or not runtime.is_separate_session:
            continue
        if limit_signals.is_stopped_running(agent) and not stops.is_stopped(run, agent_id=agent_id):
            idle.append(agent)
    return idle
