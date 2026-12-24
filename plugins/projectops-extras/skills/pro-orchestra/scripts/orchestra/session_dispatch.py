"""dispatch --session: give a task to a session that already knows the subject
Claim it for that agent > write only what is new to it into a file > return the runtime's send call, one line long
"""
from __future__ import annotations

from typing import Optional

from . import run_rules, session_model, store
from . import accounts, brief, ledger, roster, runtimes, style
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .run_context import RunContext, refusal_answer

SESSION_MESSAGE_TEMPLATE = "New task {task_id}: read {path} and follow it."


def resolve_agent(context: RunContext, session_ref: str) -> tuple:
    """(agent id, roster entry or None) of a session given as an agent id or a runtime reference"""
    agents = roster.snapshot(context.run)["agents"]
    return next(((known_id, known) for known_id, known in agents.items()
                 if session_ref in (known_id, known.get("runtime_ref"))), (session_ref, None))


def assign(context: RunContext, task: dict, session_ref: str, role: str, runtime_name: Optional[str], write_brief,
           allow_overlap: bool = False) -> dict:
    """write_brief: dispatch's (context, task id, text) > path; allow_overlap: claim even when files overlap a running task"""
    agent_id, entry = resolve_agent(context, session_ref)
    if entry and entry.get("role") == LEAD_ROLE_NAME:
        return refusal_answer(context, Refusal("role_held", {"role": LEAD_ROLE_NAME, "agent_id": agent_id}))
    runtime_name = (entry or {}).get("runtime") or runtime_name
    runtime = runtimes.get(runtime_name) if runtime_name else _own_session_runtime(context)
    # The session already runs: its own transcript or app says which model it is
    model = session_model.of(context.run, store.root_of(context.run), agent_id, entry, runtime)
    limit = run_rules.model_limit(context.effective, model)
    if limit:
        return limit
    role = (entry or {}).get("role") or role
    profile = (entry or {}).get("profile")
    if profile and (refusal := accounts.refusal(context.effective, profile)):
        return refusal_answer(context, refusal)
    if runtime is None:
        return refusal_answer(context, Refusal("runtime_mismatch", {"reason": "no runtime can message that session: pass --runtime"}))
    target = (entry or {}).get("runtime_ref") or agent_id
    ended = runtime.ended_refs()
    if ended is not None and target in ended:
        return refusal_answer(context, Refusal("session_ended", {"agent_id": agent_id, "task_id": task["id"]}))
    # worker_ref marks the session as busy for the next dispatch; the claim then makes the agent the task's owner
    recorded = ledger.record_route_reason(context.run, task["id"], f"existing session {target}", context.retry_policy(),
                                          worker_ref=target, allow_overlap=allow_overlap, agent_id=agent_id)
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    claimed = ledger.claim(context.run, task["id"], role, agent_id, runtime.name, profile, model,
                           context.lease_minutes(None), allow_overlap, context.retry_policy(), None)
    if isinstance(claimed, Refusal):
        return refusal_answer(context, claimed)
    lead = roster.who(context.run, LEAD_ROLE_NAME)
    if entry is None and lead:
        registered = roster.register_child(context.run, lead.agent_id, {
            "id": agent_id, "kind": "session", "role": role, "runtime": runtime.name, "runtime_ref": target})
        if isinstance(registered, Refusal):
            return refusal_answer(context, registered)
    text = _new_to_session(context, claimed, agent_id, is_known=entry is not None)
    path = write_brief(context, task["id"], run_rules.augment(context, claimed, text))
    message = SESSION_MESSAGE_TEMPLATE.format(task_id=task["id"], path=path)
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "role": role, "agent_id": agent_id, "runtime": runtime.name, "brief_path": str(path),
            "call": runtime.send_call(target, message),
            "summary": context.texts.text("dispatch.handed_to_session", task_id=task["id"], session=agent_id),
            "next": "make the call (call.tool with call.input); the task is already claimed for that session"}


def _own_session_runtime(context: RunContext):
    """The preferred or the caller's runtime that runs workers in their own session"""
    preferred = context.effective.get("runtimes.preferred")
    fitting = [runtime for runtime in runtimes.detected() if runtime.is_separate_session]
    return next((runtime for runtime in fitting if runtime.name == preferred), None) \
        or next((runtime for runtime in fitting if runtime.is_caller()), None) \
        or (fitting[0] if fitting else None)


def _new_to_session(context: RunContext, task: dict, agent_id: str, is_known: bool) -> str:
    """The order and the commands of this task; a session new to the run also gets the safety rule and the work style"""
    flags = f"--run {context.run_id} --agent-id {agent_id}"
    lines = [f"Task {task['id']} of orchestra run {context.run_id} is claimed for you (agent id {agent_id}). "
             f"ORCH stands for: {brief.cli_command()}",
             f"At every step: ORCH heartbeat {task['id']} {flags}",
             f"When done: ORCH report {task['id']} {flags} --summary-file <file> --path <result file>. "
             f"If you cannot finish: ORCH fail {task['id']} {flags} --reason-file <file>",
             "", *brief.order_lines(task)]
    if not is_known:
        lines += ["", brief.SAFETY_TEXT, brief.device_rule_text(f" {flags}"),
                  f"Your reply is up to {context.effective.style.report_max_lines} lines plus file paths."]
        lines += ["", *style.brief_lines(context.effective.style, task["kind"], context.project_info.key)]
    return "\n".join(lines) + "\n"
