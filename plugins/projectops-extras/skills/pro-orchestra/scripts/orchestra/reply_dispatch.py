"""Dispatch to another machine: its saved runtime, agent, model and effort > reply brief > the call on that machine
usage-guard reads only the accounts of this computer, so the answer says that the other machine's quota is not known
"""
from __future__ import annotations

from typing import Optional, Union

from . import brief, git_source, ledger, machines, reply_brief, router, runtimes
from .refusal import Refusal
from .run_context import RunContext, refusal_answer
from .runtimes.base import PERMISSIONS_SETTING, SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK, Runtime


def is_reply_task(task: dict) -> bool:
    """Its worker works on a fresh clone of one commit and answers with the reply block"""
    return bool(task.get("commit"))


def reply_brief_for(context: RunContext, task: dict) -> Union[str, Refusal]:
    repo_url = git_source.clone_url(context.project_info.root)
    return repo_url if isinstance(repo_url, Refusal) else reply_brief.build(task, context.effective, context.run_id, repo_url,
                                                               context.project_info.key)


def recording_steps(task_id: str, role: str, runtime: Runtime, model: str, agent_id: Optional[str] = None,
                    allow_overlap: bool = False) -> str:
    """The lead records for a worker that cannot: claim right after the call, report from its final reply
    agent_id: assigned by dispatch; such a worker is registered too, so send and reap know the id its runtime gave it
    """
    kind = "session" if runtime.is_separate_session else "subagent"
    registering = (f"; then orchestra_cli.py agent register --parent <your agent id> --id {agent_id} --kind {kind} --runtime {runtime.name} "
                   "--runtime-ref <id the call returned>") if agent_id else ""
    return (f"make the call, then at once orchestra_cli.py claim {task_id} --role {role} --agent-id {agent_id or '<agent id the call returned>'} "
            f"--runtime {runtime.name} --model {model}{' --allow-overlap' if allow_overlap else ''}{registering}; when it finishes, save its final reply to a file unchanged and run orchestra_cli.py report "
            f"{task_id} --reply-file <file>")


def machine_answer(context: RunContext, task: dict, role: str, write_brief, allow_overlap: bool = False) -> dict:
    """The call that starts the task's worker on its machine, or why that machine cannot take it now
    write_brief(context, task id, text) > path (dispatch keeps every brief in the same place)
    """
    machine = machines.find(task["machine"])
    refusal = machines.unknown_refusal(task["machine"]) if machine is None else _machine_refusal(machine)
    if refusal:
        return refusal_answer(context, refusal)
    worker_brief = reply_brief_for(context, task)
    if isinstance(worker_brief, Refusal):
        return refusal_answer(context, worker_brief)
    runtime = runtimes.get(machine.runtime)
    agent, model = machine.worker["agent"], machine.worker["model"]
    title = brief.one_line(f"{role} {task['id']} ({machine.name}): {task['title']}")
    env = {SESSION_ENV_RUN: context.run_id, SESSION_ENV_ROLE: role, SESSION_ENV_TASK: task["id"]}
    settings = {PERMISSIONS_SETTING: context.effective.get(f"workers.{PERMISSIONS_SETTING}")}
    # A custom provider is named after its base one (claude-b), which decides the never-asking mode id
    call = runtime.spawn_call(worker_brief, agent, model, "", env, title, settings, provider=agent.partition("-")[0],
                              machine=machine.target(), effort=context.effective.get("workers.effort"))
    route_reason = f"{task['kind']}: runs on {machine.name} ({machine.os}) with {agent}/{model} through {runtime.name}"
    recorded = ledger.record_route_reason(context.run, task["id"], route_reason, context.retry_policy(), machine_ref=machine.ref,
                                          allow_overlap=allow_overlap)
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    brief_path = write_brief(context, task["id"], worker_brief)
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "kind": task["kind"], "mode": router.MODE_SESSION, "role": role, "runtime": runtime.name, "machine": machine.name,
            "model": f"{agent}/{model}", "route_reason": route_reason, "call": call, "brief_path": str(brief_path),
            "warnings": [context.texts.text("dispatch.other_machine_usage", machine=machine.name, agent=agent)],
            "summary": context.texts.text("dispatch.started_on_machine", task_id=task["id"], kind=task["kind"], machine=machine.name,
                                          agent=agent, model=model, brief_path=brief_path),
            "next": recording_steps(task["id"], role, runtime, f"{agent}/{model}", allow_overlap=allow_overlap)}


def _machine_refusal(machine: machines.Machine) -> Optional[Refusal]:
    runtime = runtimes.get(machine.runtime) if machine.runtime else None
    if not machine.is_ready or runtime is None or not runtime.can_reach_machines:
        return Refusal("machine_not_ready", {"name": machine.name})
    row = machines.live_row(machine)
    return None if row["is_online"] else Refusal("machine_offline", {"name": machine.name, "problem": row["problem"] or "offline"})
