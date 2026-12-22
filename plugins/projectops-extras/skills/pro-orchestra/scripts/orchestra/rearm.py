"""At lead take: the waits of live workers go to the new lead, so a finished worker wakes it without a manual wait"""
from __future__ import annotations

from types import SimpleNamespace

from . import detached, ledger, roster, runtimes, store, wait_commands
from .brief import cli_command
from .run_context import RunContext
from .shell_words import quoted


def waits_for(context: RunContext) -> dict:
    """{waits_armed: [task ids], waits_manual: [commands]}; manual when nothing can message the new lead from outside"""
    tasks = [task["id"] for task in ledger.list_tasks(context.run) if _has_separate_worker(context, task)]
    if wait_commands.lead_wake_command(context.run, "probe") is None:
        return {"waits_armed": [], "waits_manual": [
            f"{cli_command()} wait --worker {quoted(task_id)} --here --run {quoted(context.run_id)}" for task_id in tasks]}
    watched = _watched_tasks(context)
    armed = []
    for task_id in tasks:
        if task_id not in watched:
            wait_commands.start_worker_wait(context.run, context.run_id, task_id)
            armed.append(task_id)
    return {"waits_armed": armed, "waits_manual": []}


def _has_separate_worker(context: RunContext, task: dict) -> bool:
    """Held by a worker with a session of its own: an in-process one ended with the old lead"""
    if task.get("status") not in ledger.HELD_STATUSES or not task.get("agent_id") or task.get("machine"):
        return False
    agent = roster.agent_by_id(context.run, task["agent_id"])
    runtime = runtimes.get(agent.runtime or "") if agent else None
    return bool(runtime and runtime.is_separate_session)


def _watched_tasks(context: RunContext) -> set:
    """Tasks a live detached job already waits for; a --here job belongs to the old lead's session"""
    records = (store.read_json(path, {}) for path in wait_commands.jobs_folder(str(context.run)).glob("*.json"))
    return {record["worker_task"] for record in records
            if record.get("worker_task") and record.get("status") == "running" and not record.get("is_here")
            and (_is_alive(record.get("supervisor_pid"), record.get("supervisor_started_at"))
                 or _is_alive(record.get("pid"), record.get("pid_started_at")))}


def _is_alive(pid, started_at) -> bool:
    return bool(pid) and detached.process_start(pid) == started_at
