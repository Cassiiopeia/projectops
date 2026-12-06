"""Dispatch command of orchestra_cli: choose runtime and profile, write the worker brief, return the call that starts the worker
Never claims: the worker claims the task itself as its first command, because its agent id exists only after the call
"""
from __future__ import annotations

import argparse
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from . import brief, ledger, roster, router, runtimes, usage
from .checkpoints import CHECKPOINTS_FOLDER_NAME
from .defaults import LEAD_ROLE_NAME
from .projectops_paths import temp_dir
from .config import Effective
from .refusal import Refusal
from .router_commands import GATE_NEXT_STEPS
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .runtimes.base import SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK, Runtime
from .store import SKILL_FOLDER_NAME

DEFAULT_WORKER_ROLE = "worker"
# Briefs and their calls are drafts: OS temp folder, one file per run and task
BRIEF_FILE_NAME_TEMPLATE = "brief-{run_id}-{task_id}.md"
# An in-process sub-agent gets the id <role>-<task>-<random hex> (it cannot read an id of its own); bytes of randomness in it
AGENT_ID_RANDOM_BYTES = 2


# Command

def cmd_dispatch(args) -> dict:
    """Task > runtime > gates > profile and model > brief > the call that starts the worker (the ledger keeps the reason)"""
    task_id = args.task_id or args.task_option
    if not task_id:
        return {"ok": False, "code": "bad_args", "summary": "dispatch needs the id of the task to start a worker for",
                "next": "orchestra_cli.py dispatch <task id>"}

    def execute(context: RunContext) -> dict:
        refusal = ledger.run_closed_refusal(context.run) or roster.role_name_refusal(args.role)
        if refusal:
            return refusal_answer(context, refusal)
        task = ledger.dispatchable_task(context.run, task_id, context.retry_policy())
        if isinstance(task, Refusal):
            return refusal_answer(context, task)
        refusal = router.kind_refusal(context.effective, task["kind"])
        if refusal:
            return refusal_answer(context, refusal)
        # Dispatch always asks for a worker, so the work counts as large
        decision = router.route(context.effective, task["kind"], router.ESTIMATE_LARGE, args.is_long,
                                args.needs_other_account)
        decision_fields = {"task_id": task["id"], "kind": task["kind"], "mode": decision.mode, "route_reason": decision.reason}
        runtime = _choose_runtime(args.runtime, decision.mode, context.effective.get("runtimes.preferred"))
        if isinstance(runtime, Refusal):
            return {**refusal_answer(context, runtime), **decision_fields}
        gate_reasons = router.gates(context.run, context.effective, task["kind"], task["id"])
        if gate_reasons:
            return _gated_answer(context, decision_fields, gate_reasons)
        placement = _choose_placement(context, task["kind"], runtime, args.successor_profile)
        if isinstance(placement, Refusal):
            return {**refusal_answer(context, placement), **decision_fields}
        return _started_answer(context, task, decision, runtime, placement, args.role)

    return in_run(args, execute)


# Runtime

def _choose_runtime(requested_name: Optional[str], mode: str, preferred_name: Optional[str] = None) -> Union[Runtime, Refusal]:
    """The named runtime, else the setup's preferred one when it fits, else the first detected one that fits
    A task that needs its own session needs a session runtime
    """
    needs_session = mode == router.MODE_SESSION
    if requested_name:
        runtime = runtimes.get(requested_name)
        if runtime is None:
            return Refusal("unknown_runtime", {"runtime": requested_name, "runtimes": runtimes.names()})
        if not runtime.detect():
            return Refusal("runtime_unavailable", {"reason": f"{requested_name} is not set up on this machine"})
        if needs_session and not runtime.is_separate_session:
            return Refusal("runtime_mismatch", {"reason": f"the task needs its own agent session (long run or another account), "
                                                          f"which {requested_name} cannot give"})
        return runtime
    usable = [runtime for runtime in runtimes.detected() if runtime.is_separate_session or not needs_session]
    if usable:
        return next((runtime for runtime in usable if runtime.name == preferred_name), usable[0])
    wanted = "a separate agent session" if needs_session else "an agent runtime"
    return Refusal("runtime_unavailable", {"reason": f"no detected runtime of {', '.join(runtimes.names())} gives {wanted}"})


def _runtime_settings(effective: Effective, runtime: Runtime) -> dict:
    """The config section runtimes.<name> (empty when unset or not a mapping)"""
    settings = effective.get(f"runtimes.{runtime.name}")
    return settings if isinstance(settings, dict) else {}


# Profile and model

@dataclass(frozen=True)
class _ProfilePlacement:
    """Where the worker will run: the choice (no profile for a sub-agent on an unknown lead account) and the runtime's name for it"""
    choice: router.Choice
    agent_name: str

    @property
    def model_name(self) -> str:
        """provider:model > model (what the runtime's call takes)"""
        return _model_name_of(self.choice)


def _choose_placement(context: RunContext, kind: str, runtime: Runtime,
                      successor_profile: Optional[str]) -> Union[_ProfilePlacement, Refusal]:
    """usage-guard rows and per-model go answers > profiles this runtime can use > profile and model > the runtime's name for it
    An in-process sub-agent runs on the lead's account: only its model is chosen (router.choose_subagent_model)
    """
    lead_profile = _lead_profile(context.run)
    is_sub_agent = not runtime.is_separate_session
    try:
        # A sub-agent with no known lead profile has no account to ask usage-guard about
        profiles, pick_answers = ([], {}) if is_sub_agent and not lead_profile else usage.read_status_and_picks(
            router.model_names_for_kind(context.effective, kind))
    except usage.UsageGuardError as error:
        return Refusal(error.code, {"detail": error.detail})
    candidates, skipped = _candidates_for_runtime(runtime, usage.with_go_models(profiles, pick_answers), lead_profile)
    if is_sub_agent:
        choice = router.choose_subagent_model(context.effective, kind, candidates, lead_profile, successor_profile)
    elif candidates:
        choice = router.choose_profile(context.effective, kind, candidates, lead_profile, successor_profile)
    else:
        choice = Refusal("no_usable_profile", {"kind": kind, "tier": context.effective.get("kinds")[kind],
                                               "skipped": skipped or ["usage-guard lists no profile"]})
    if isinstance(choice, Refusal):
        if skipped and choice.code == "no_usable_profile":
            return Refusal(choice.code, {**choice.details, "skipped": [*skipped, *choice.details.get("skipped", [])]})
        return choice
    provider = choice.model.partition(":")[0]
    if not runtime.can_run(provider):
        return Refusal("runtime_mismatch", {"reason": f"{runtime.name} cannot run {choice.model} (provider {provider})"})
    pick_candidate = usage.pick_candidate(pick_answers.get(_model_name_of(choice)), choice.profile)
    agent_name = runtime.agent_name_for(pick_candidate, choice.profile)
    if agent_name is None:
        return Refusal("no_runtime_profile", {"runtime": runtime.name, "profile": choice.profile})
    return _ProfilePlacement(choice, agent_name)


def _candidates_for_runtime(runtime: Runtime, profiles: list, lead_profile: Optional[str]) -> tuple:
    """(profiles the runtime can serve, why the others were left out)
    An in-process sub-agent runs on the lead's account (router.lead_account_only)
    """
    kept, skipped = [], []
    for profile in profiles:
        if not runtime.can_run(profile.provider):
            skipped.append(f"{profile.profile_alias}: runtime {runtime.name} cannot run provider {profile.provider}")
            continue
        kept.append(profile)
    if not runtime.is_separate_session:
        kept, left_out = router.lead_account_only(kept, lead_profile)
        skipped += left_out
    return kept, skipped


def _model_name_of(choice: router.Choice) -> str:
    return choice.model.partition(":")[2]


def _lead_profile(run: Path) -> Optional[str]:
    lead = roster.who(run, LEAD_ROLE_NAME)
    return lead.profile if lead else None


# Answers

def _gated_answer(context: RunContext, decision_fields: dict, gate_reasons: list) -> dict:
    gate_texts = ", ".join(context.texts.text(f"route.gate.{gate}") for gate in gate_reasons)
    return {"ok": False, "code": "gated", "project": context.project_info.key, "run_id": context.run_id, **decision_fields,
            "gates": gate_reasons, "can_dispatch": False,
            "summary": context.texts.text("route.paused", reasons=gate_texts), "next": GATE_NEXT_STEPS[gate_reasons[0]]}


def _started_answer(context: RunContext, task: dict, decision: router.Route, runtime: Runtime,
                    placement: _ProfilePlacement, role: str) -> dict:
    """Write the brief > build the call > keep the route reason on the task > answer with the call"""
    choice = placement.choice
    runtime_settings = _runtime_settings(context.effective, runtime)
    # An in-process sub-agent cannot read an id of its own, so dispatch assigns one; a session worker reads its own
    agent_id = None if runtime.is_separate_session else f"{role}-{task['id']}-{secrets.token_hex(AGENT_ID_RANDOM_BYTES)}"
    repo_root = context.project_info.root
    lead = roster.who(context.run, LEAD_ROLE_NAME)
    worker_brief = brief.build(task, context.effective, context.run_id, role, brief.WorkerPlacement(
        runtime=runtime.name, profile=choice.profile, model=choice.model, checkpoint_dir=context.run / CHECKPOINTS_FOLDER_NAME,
        repo_root=repo_root, agent_id=agent_id, lead_agent_id=lead.agent_id if lead else None))
    brief_path = _write_brief(context, task["id"], worker_brief)
    env = {SESSION_ENV_RUN: context.run_id, SESSION_ENV_ROLE: role, SESSION_ENV_TASK: task["id"]}
    # Title starts with the assigned agent id, or role and task id when the worker reads its own
    title_prefix = agent_id or f"{role} {task['id']}"
    title = brief.one_line(f"{title_prefix}: {task['title']}")
    call = runtime.spawn_call(worker_brief, placement.agent_name, runtime.model_name_for(placement.model_name, runtime_settings),
                              str(repo_root), env, title, runtime_settings)
    place = f"on {choice.profile} with {choice.model}" if choice.profile else f"with {choice.model} on the lead's account"
    route_reason = f"{decision.reason}; {runtime.name} {place} ({choice.reason})"
    recorded = ledger.record_route_reason(context.run, task["id"], route_reason, context.retry_policy())
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    summary_key = "dispatch.started" if choice.profile else "dispatch.started_on_lead_account"
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "kind": task["kind"], "mode": decision.mode, "role": role, "runtime": runtime.name, "agent_id": agent_id,
            "profile": choice.profile, "model": choice.model, "tier": choice.tier, "profile_reason": choice.reason,
            "route_reason": route_reason, "call": call, "brief_path": str(brief_path),
            "summary": context.texts.text(summary_key, task_id=task["id"], kind=task["kind"], runtime=runtime.name,
                                          profile=choice.profile, model=choice.model, brief_path=brief_path),
            "next": f"make the call (call.tool with call.input); the worker claims {task['id']} itself, "
                    "then orchestra_cli.py status shows it"}
    _, forbid_problem = brief.forbidden_commands(context.effective)
    if forbid_problem:
        answer["warnings"] = [context.texts.text("dispatch.forbid_ignored", problem=forbid_problem)]
    return answer


def _write_brief(context: RunContext, task_id: str, worker_brief: str) -> Path:
    folder = temp_dir(SKILL_FOLDER_NAME)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / BRIEF_FILE_NAME_TEMPLATE.format(run_id=context.run_id, task_id=task_id)
    path.write_text(worker_brief, encoding="utf-8")
    return path


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add dispatch to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    dispatch = commands_parser.add_parser("dispatch", parents=[common, run_option],
                                          help="start a worker for a task: runtime, profile, model, brief and the call to make")
    dispatch.add_argument("task_id", nargs="?", help="id of the task to start a worker for")
    dispatch.add_argument("--task", dest="task_option", help="same as the task id argument (kept for older calls)")
    dispatch.add_argument("--runtime", help=f"runtime to use ({', '.join(runtimes.names())}); default: the first detected one that fits")
    dispatch.add_argument("--role", default=DEFAULT_WORKER_ROLE, help="role name of the worker (default: worker)")
    dispatch.add_argument("--long", dest="is_long", action="store_true",
                          help="the work runs long or must outlive a lead handoff (then it needs its own session)")
    dispatch.add_argument("--needs-other-account", action="store_true",
                          help="the current account has no room (then it needs its own session on another account)")
    dispatch.add_argument("--successor-profile",
                          help="profile alias of the next lead; kept away from workers while reserve.lead is on")
    dispatch.set_defaults(handler=cmd_dispatch)
