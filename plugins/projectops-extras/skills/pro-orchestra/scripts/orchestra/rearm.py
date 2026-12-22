"""At lead take: the workers still running go on the run's watcher, which wakes whoever leads now"""
from __future__ import annotations

from . import ledger, roster, runtimes, wait_commands, wait_owner, worker_watch
from .brief import cli_command
from .run_context import RunContext
from .shell_words import quoted


def waits_for(context: RunContext) -> dict:
    """{waits_armed: [task ids], waits_manual: [commands]}; manual when nothing can message the new lead from outside"""
    tasks = [task["id"] for task in ledger.list_tasks(context.run) if _has_separate_worker(context, task)]
    if not tasks:
        return {"waits_armed": [], "waits_manual": []}
    if wait_owner.lead_command(context.run, "probe") is None:
        return {"waits_armed": [], "waits_manual": [
            f"{cli_command()} wait {' '.join(f'--worker {quoted(task_id)}' for task_id in tasks)} --here "
            f"--run {quoted(context.run_id)}"]}
    worker_watch.add(context.run, tasks, False)
    wait_commands.start_watcher(context.run_id)
    return {"waits_armed": tasks, "waits_manual": []}


def _has_separate_worker(context: RunContext, task: dict) -> bool:
    """Held by a worker with a session of its own: an in-process one ended with the old lead"""
    if task.get("status") not in ledger.HELD_STATUSES or not task.get("agent_id") or task.get("machine"):
        return False
    agent = roster.agent_by_id(context.run, task["agent_id"])
    runtime = runtimes.get(agent.runtime or "") if agent else None
    return bool(runtime and runtime.is_separate_session)
