"""Dispatch command of orchestra_cli: choose runtime and profile, write the worker brief, return the call that starts the worker
Never claims: the worker claims the task itself as its first command, because its agent id exists only after the call
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from . import brief, ledger, roster, router, runtimes, usage
from .defaults import LEAD_ROLE_NAME
from .projectops_paths import temp_dir
from .refusal import Refusal
from .router_commands import GATE_NEXT_STEPS
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .runtimes.base import SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK, Runtime
from .store import SKILL_FOLDER_NAME

DEFAULT_WORKER_ROLE = "worker"
# Briefs and their calls are drafts: OS temp folder, one file per run and task
BRIEF_FILE_NAME_TEMPLATE = "brief-{run_id}-{task_id}.md"
# Run folder > where long jobs save per-item results
CHECKPOINTS_FOLDER_NAME = "checkpoints"


# Command

def cmd_dispatch(args) -> dict:
    """Task > runtime > gates > profile and model > brief > the call that starts the worker (the ledger keeps the reason)"""
    def execute(context: RunContext) -> dict:
        task = ledger.dispatchable_task(context.run, args.task_id, context.retry_policy())
        if isinstance(task, Refusal):
            return refusal_answer(context, task)
        refusal = router.kind_refusal(context.effective, task["kind"])
        if refusal:
            return refusal_answer(context, refusal)
        # Dispatch always asks for a worker, so the work counts as large
        decision = router.route(context.effective, task["kind"], router.ESTIMATE_LARGE, args.is_long,
                                args.needs_other_account)
        decision_fields = {"task_id": task["id"], "kind": task["kind"], "mode": decision.mode, "route_reason": decision.reason}
        runtime = _choose_runtime(args.runtime, decision.mode)
        if isinstance(runtime, Refusal):
            return {**refusal_answer(context, runtime), **decision_fields}
        gate_reasons = router.gates(context.run, context.effective, task["kind"])
        if gate_reasons:
            return _gated_answer(context, decision_fields, gate_reasons)
        placement = _choose_placement(context, task["kind"], runtime, args.successor_profile)
        if isinstance(placement, Refusal):
            return {**refusal_answer(context, placement), **decision_fields}
        return _started_answer(context, task, decision, runtime, placement, args.role)

    return in_run(args, execute)


# Runtime

def _choose_runtime(requested_name: Optional[str], mode: str) -> Union[Runtime, Refusal]:
    """The named runtime, else the first detected one that fits: a task that needs its own session needs a session runtime"""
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
        return usable[0]
    wanted = "a separate agent session" if needs_session else "an agent runtime"
    return Refusal("runtime_unavailable", {"reason": f"no detected runtime of {', '.join(runtimes.names())} gives {wanted}"})


# Profile and model

@dataclass(frozen=True)
class _ProfilePlacement:
    """Where the worker will run: the profile choice and the runtime's own name for that account"""
    choice: router.Choice
    agent_name: str

    @property
    def model_name(self) -> str:
        """provider:model > model (what the runtime's call takes)"""
        return _model_name_of(self.choice)


def _choose_placement(context: RunContext, kind: str, runtime: Runtime,
                      successor_profile: Optional[str]) -> Union[_ProfilePlacement, Refusal]:
    """usage-guard rows and per-model go answers > profiles this runtime can use > best profile > the runtime's name for it"""
    model_names = router.model_names_for_kind(context.effective, kind)
    try:
        profiles = usage.status()
        pick_answers = {model_name: usage.pick(model_name) for model_name in sorted(set(model_names))}
    except usage.UsageGuardError as error:
        return Refusal(error.code, {"detail": error.detail})
    lead_profile = _lead_profile(context.run)
    candidates, skipped = _candidates_for_runtime(runtime, usage.with_go_models(profiles, pick_answers), lead_profile)
    if not candidates:
        return Refusal("no_usable_profile", {"kind": kind, "tier": context.effective.get("kinds")[kind],
                                             "skipped": skipped or ["usage-guard lists no profile"]})
    choice = router.choose_profile(context.effective, kind, candidates, lead_profile, successor_profile)
    if isinstance(choice, Refusal):
        if skipped and choice.code == "no_usable_profile":
            return Refusal(choice.code, {**choice.details, "skipped": [*skipped, *choice.details.get("skipped", [])]})
        return choice
    pick_candidate = _pick_candidate(pick_answers.get(_model_name_of(choice)), choice.profile)
    agent_name = runtime.agent_name_for(pick_candidate, choice.profile)
    if agent_name is None:
        return Refusal("no_runtime_profile", {"runtime": runtime.name, "profile": choice.profile})
    return _ProfilePlacement(choice, agent_name)


def _candidates_for_runtime(runtime: Runtime, profiles: list, lead_profile: Optional[str]) -> tuple:
    """(profiles the runtime can serve, why the others were left out)
    An in-process sub-agent runs on the lead's account: when the lead's profile is known and listed, only it stays
    """
    kept, skipped = [], []
    for profile in profiles:
        if not runtime.can_run(profile.provider):
            skipped.append(f"{profile.profile_alias}: runtime {runtime.name} cannot run provider {profile.provider}")
            continue
        kept.append(profile)
    if not runtime.is_separate_session and lead_profile in {profile.profile_alias for profile in kept}:
        skipped += [f"{profile.profile_alias}: a sub-agent shares the lead's account ({lead_profile})"
                    for profile in kept if profile.profile_alias != lead_profile]
        kept = [profile for profile in kept if profile.profile_alias == lead_profile]
    return kept, skipped


def _model_name_of(choice: router.Choice) -> str:
    return choice.model.partition(":")[2]


def _pick_candidate(pick_answer, profile_alias: str) -> dict:
    candidates = pick_answer.get("candidates") if isinstance(pick_answer, dict) else None
    return next((candidate for candidate in candidates or []
                 if isinstance(candidate, dict) and candidate.get("alias") == profile_alias), {})


def _lead_profile(run: Path) -> Optional[str]:
    lead = roster.who(run, LEAD_ROLE_NAME)
    return lead.profile if lead else None


# Answers

def _gated_answer(context: RunContext, decision_fields: dict, gate_reasons: list) -> dict:
    gate_texts = ", ".join(context.texts.text(f"route.gate.{gate}") for gate in gate_reasons)
    return {"ok": False, "code": "gated", "project": context.project_info.key, "run_id": context.run_id, **decision_fields,
            "gates": gate_reasons, "can_dispatch": False,
            "summary": context.texts.text("route.paused", reasons=gate_texts), "next": GATE_NEXT_STEPS[gate_reasons[0]]}


def _started_answer(context: RunContext, task: dict, decision: router.Route, runtime: Runtime, placement: _ProfilePlacement,
                    role: str) -> dict:
    """Write the brief > build the call > keep the route reason on the task > answer with the call"""
    worker_brief = brief.build(task, context.effective, context.run_id, role, brief.WorkerPlacement(
        runtime=runtime.name, profile=placement.choice.profile, model=placement.choice.model,
        checkpoint_dir=context.run / CHECKPOINTS_FOLDER_NAME, has_own_session=runtime.is_separate_session))
    brief_path = _write_brief(context, task["id"], worker_brief)
    env = {SESSION_ENV_RUN: context.run_id, SESSION_ENV_ROLE: role, SESSION_ENV_TASK: task["id"]}
    call = runtime.spawn_call(worker_brief, placement.agent_name, placement.model_name, str(context.project_info.root), env,
                              f"{role} {task['id']}: {task['title']}")
    route_reason = (f"{decision.reason}; {runtime.name} on {placement.choice.profile} with {placement.choice.model} "
                    f"({placement.choice.reason})")
    recorded = ledger.record_route_reason(context.run, task["id"], route_reason, context.retry_policy())
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "kind": task["kind"], "mode": decision.mode, "role": role, "runtime": runtime.name,
            "profile": placement.choice.profile, "model": placement.choice.model, "tier": placement.choice.tier,
            "profile_reason": placement.choice.reason, "route_reason": route_reason, "call": call,
            "brief_path": str(brief_path),
            "summary": context.texts.text("dispatch.started", task_id=task["id"], kind=task["kind"], runtime=runtime.name,
                                          profile=placement.choice.profile, model=placement.choice.model,
                                          brief_path=brief_path),
            "next": f"make the call (call.tool with call.input); the worker claims {task['id']} itself, "
                    "then orchestra_cli.py status shows it"}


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
    dispatch.add_argument("--task", dest="task_id", required=True, help="id of the task to start a worker for")
    dispatch.add_argument("--runtime", help=f"runtime to use ({', '.join(runtimes.names())}); default: the first detected one that fits")
    dispatch.add_argument("--role", default=DEFAULT_WORKER_ROLE, help="role name of the worker (default: worker)")
    dispatch.add_argument("--long", dest="is_long", action="store_true",
                          help="the work runs long or must outlive a lead handoff (then it needs its own session)")
    dispatch.add_argument("--needs-other-account", action="store_true",
                          help="the current account has no room (then it needs its own session on another account)")
    dispatch.add_argument("--successor-profile",
                          help="profile alias of the next lead; kept away from workers while reserve.lead is on")
    dispatch.set_defaults(handler=cmd_dispatch)
