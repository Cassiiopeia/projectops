"""Dispatch to another machine: its saved runtime, agent, model and effort > reply brief > the call on that machine
usage-guard reads only the accounts of this computer, so the answer says that the other machine's quota is not known
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Optional, Union

from . import run_rules
from . import brief, git_source, group_commands, ledger, machines, model_seats, reply_brief, router, runtimes
from .refusal import Refusal
from .run_context import RunContext, refusal_answer
from .runtimes.base import PERMISSIONS_SETTING, SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK, Runtime


def is_reply_task(task: dict) -> bool:
    """Its worker works on a fresh clone of one commit and answers with the reply block"""
    return bool(task.get("commit"))


def reply_brief_for(context: RunContext, task: dict) -> Union[str, Refusal]:
    root, project_key = group_commands.task_repository(context, task)
    repo_url = git_source.clone_url(root)
    return repo_url if isinstance(repo_url, Refusal) else reply_brief.build(task, context.effective, context.run_id, repo_url,
                                                               project_key)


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


def machine_answer(context: RunContext, task: dict, role: str, write_brief, allow_overlap: bool = False,
                   workspaces_file=None) -> dict:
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
    limit = run_rules.model_limit(context.effective, model)
    if limit:
        return limit
    # A self-hosted model on that machine: its seats are counted here, the worker there never claims
    seat = model_seats.of_machine_worker(context.effective, machine.name, agent, model)
    reserved = model_seats.reserve(context, seat, task["id"]) if seat else None
    if isinstance(reserved, Refusal):
        return refusal_answer(context, reserved)
    worker_brief = run_rules.augment(context, task, worker_brief)
    if not machine.start and runtime.finds_machine_start:
        resolved = resolve_workspace(machine, group_commands.task_repository(context, task)[1], workspaces_file, runtime)
        if isinstance(resolved, dict):
            return resolved
        machine = replace(machine, start=resolved)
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


def resolve_workspace(machine, project, source, runtime):
    """Resolve a unique workspace from the remote MCP result before recording dispatch."""
    folder = machine.repos.get(project)
    if not source:
        call = runtime.discovery_calls(machine.ref)["starts"]
        call["note"] = "Return the workspace list as JSON for automatic matching. Do not start an agent yet."
        if folder:
            call["input"]["cwd"] = folder
        return {"ok": True, "code": "workspace_lookup", "action": "lookup", "call": call,
                "summary": "Resolve the remote workspace before spawning",
                "next": "save the returned JSON and repeat dispatch with --workspaces-file PATH. Do not claim yet."}
    try:
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = []
    rows = data.get("workspaces", []) if isinstance(data, dict) else data
    # 원격 경로가 여러 개면 첫 결과를 임의로 고르지 않는다.
    matches = [row["workspaceId"] for row in (rows if isinstance(rows, list) else [])
               if isinstance(row, dict) and isinstance(row.get("workspaceId"), str) and row["workspaceId"]
               and row.get("serverId", machine.ref) == machine.ref and (not folder or row.get("cwd") == folder)]
    if len(matches) == 1:
        return matches[0]
    return {"ok": False, "code": "workspace_ambiguous", "summary": "No unique workspace. Set machine add --repo or --start."}


def _machine_refusal(machine: machines.Machine) -> Optional[Refusal]:
    runtime = runtimes.get(machine.runtime) if machine.runtime else None
    if not machine.is_ready or runtime is None or not runtime.can_reach_machines:
        return Refusal("machine_not_ready", {"name": machine.name})
    row = machines.live_row(machine)
    return None if row["is_online"] else Refusal("machine_offline", {"name": machine.name, "problem": row["problem"] or "offline"})
