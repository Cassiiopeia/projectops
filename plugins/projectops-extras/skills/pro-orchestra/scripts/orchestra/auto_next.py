"""workers.auto_next=on: a worker with nothing left to do gets the next ready task of the ledger

Called by the watcher at each look, at most one worker a look. Model cap, accounts and overlap are checked by the same
code as `dispatch --session`, and nobody is given work on an account usage-guard does not say go for.
"""
from __future__ import annotations

from pathlib import Path

from . import dispatch_commands, ledger, limit_signals, project, roster, runtimes, session_dispatch, stops, strings
from .defaults import LEAD_ROLE_NAME
from .run_context import RunContext

SETTING_ON = "on"


def give(run: Path, root, effective) -> list:
    """One idle worker > one ready task > the run message; returns (agent, task id, text) entries, empty when nothing to do"""
    if effective.get("workers.auto_next") != SETTING_ON or root is None or stops.is_stopped(run):
        return []
    ready = [task for task in ledger.ready_tasks(run) if not task.get("machine")]
    if not ready:
        return []
    for agent in _idle_workers(run):
        if not limit_signals.is_account_free(agent.profile):
            continue
        context = RunContext(strings.Strings("en"), project.detect(Path(root)), run, run.name)
        for task in ready:
            answer = session_dispatch.assign(context, task, agent.agent_id, agent.role, agent.runtime,
                                             dispatch_commands._write_brief)
            if answer.get("ok"):
                message = session_dispatch.SESSION_MESSAGE_TEMPLATE.format(task_id=task["id"], path=answer["brief_path"])
                return [(agent, task["id"], message)]
    return []


def _idle_workers(run: Path) -> list:
    """Workers in their own session that finished every task they were given and are not running now"""
    tasks = ledger.list_tasks(run)
    busy = {task.get("agent_id") for task in tasks if task.get("status") != "verified"}
    done = {task.get("agent_id") for task in tasks if task.get("status") == "verified"}
    idle = []
    for agent_id in sorted(done - busy - {None}):
        agent = roster.agent_by_id(run, agent_id)
        runtime = runtimes.get(agent.runtime or "") if agent else None
        if agent is None or agent.role == LEAD_ROLE_NAME or runtime is None or not runtime.is_separate_session:
            continue
        if limit_signals.is_stopped_running(agent) and not stops.is_stopped(run, agent_id=agent_id):
            idle.append(agent)
    return idle
