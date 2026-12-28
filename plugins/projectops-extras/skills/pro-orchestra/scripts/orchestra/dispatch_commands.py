"""Dispatch command of orchestra_cli: choose runtime and profile, write the worker brief, return the call that starts the worker
Never claims: the worker claims the task itself as its first command, because its agent id exists only after the call
"""
from __future__ import annotations

import argparse
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from . import run_rules
from . import accounts, assign, assign_choice, brief, caller_identity, flows, group_commands, ledger, local_first, model_seats, reply_dispatch, roster, router, runtimes, seat, session_dispatch, unlimited, usage
from .checkpoints import CHECKPOINTS_FOLDER_NAME
from .defaults import LEAD_ROLE_NAME, WORKER_MODE_AUTO, WORKER_MODE_OPEN_TABS, WORKER_MODE_SPAWN, WORKER_MODE_SUBAGENT
from .projectops_paths import temp_dir
from .config import Effective
from .refusal import Refusal
from .router_commands import GATE_NEXT_STEPS
from .run_context import RunContext, in_run, refusal_answer, run_option_parser, text_params
from .runtimes.base import PERMISSIONS_SETTING, SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK, Runtime
from .shell_words import quoted
from .store import SKILL_FOLDER_NAME

DEFAULT_WORKER_ROLE = "worker"
# Briefs and their calls are drafts: OS temp folder, one file per run and task
BRIEF_FILE_NAME_TEMPLATE = "brief-{run_id}-{task_id}.md"
# The prompt of a worker on this computer: the brief stays in its file, so the lead does not write it a second time
BRIEF_POINTER_TEMPLATE = "You are an orchestra worker. Read {path} now and follow it: it is your order."
# An in-process sub-agent gets the id <role>-<task>-<random hex> (it cannot read an id of its own); bytes of randomness in it
AGENT_ID_RANDOM_BYTES = 2


# Command

def _command_step(context: RunContext, task: dict) -> dict:
    """A step with a command takes no worker: run it (again) as a job"""
    record = flows.start(context.run, task["id"], group_commands.repo_folder(context),
                         caller_identity.known_agent_id(context.run))
    if isinstance(record, Refusal):
        return refusal_answer(context, record)
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "job": record["id"], "log": record["log"],
            "summary": context.texts.text("flow.step_started", task_id=task["id"], step=task["step"], job=record["id"]),
            "next": "no worker is needed: you are woken when it fails or when the next step needs one"}


def dispatch_one(args) -> dict:
    """Task > route > worker mode > gates > open idle tab, or runtime, profile and model > brief > the call to make
    The ledger keeps the reason
    """
    task_id = args.task_id
    if not task_id:
        return {"ok": False, "code": "bad_args", "summary": "dispatch needs the id of the task to start a worker for",
                "next": "orchestra_cli.py dispatch <task id>"}

    def execute(context: RunContext) -> dict:
        refusal = ledger.run_closed_refusal(context.run) or roster.role_name_refusal(args.role)
        if refusal:
            return refusal_answer(context, refusal)
        session_agent_id = session_dispatch.resolve_agent(context, args.session)[0] if args.session else None
        task = ledger.dispatchable_task(context.run, task_id, context.retry_policy(), args.allow_overlap, session_agent_id)
        if isinstance(task, Refusal):
            return refusal_answer(context, task)
        refusal = router.kind_refusal(context.effective, task["kind"])
        if refusal:
            return refusal_answer(context, refusal)
        if task.get("command"):
            return _command_step(context, task)
        model_seats.release_pending(context.run_id, task["id"])
        requested = _requested_account(args, task)
        if isinstance(requested, Refusal):
            return refusal_answer(context, requested)
        if task.get("machine") and not accounts.is_machine_allowed(context.effective, task["machine"]):
            return refusal_answer(context, Refusal("account_unknown_on_machine", {
                "accounts": accounts.allowed(context.effective), "machine": task["machine"]}))
        if task.get("machine"):
            gate_reasons = router.gates(context.run, context.effective, task["kind"], task["id"], is_on_other_machine=True)
            if gate_reasons:
                return _gated_answer(context, {"task_id": task["id"], "kind": task["kind"], "machine": task["machine"]}, gate_reasons)
            return reply_dispatch.machine_answer(context, task, args.role, write_brief, args.allow_overlap, args.workspaces_file, args.seat_file)
        if args.session:
            return session_dispatch.assign(context, task, args.session, args.role, args.runtime, write_brief, args.allow_overlap)
        # Dispatch always asks for a worker, so the work counts as large
        is_other_account = args.needs_other_account or (
            requested is not None and requested.profile != _lead_profile(context.run))
        decision = router.route(context.effective, task["kind"], router.ESTIMATE_LARGE, args.is_long, is_other_account)
        decision_fields = {"task_id": task["id"], "kind": task["kind"], "mode": decision.mode, "route_reason": decision.reason}
        worker_mode = _worker_mode(context.effective)
        refusal = _worker_mode_refusal(worker_mode, decision.mode)
        if refusal:
            return {**refusal_answer(context, refusal), **decision_fields}
        gate_reasons = router.gates(context.run, context.effective, task["kind"], task["id"])
        if gate_reasons:
            return _gated_answer(context, decision_fields, gate_reasons)
        # An open tab's account and model cannot be seen: an account list or a matching assign entry skips open tabs
        # An open tab runs on its own account, which usage-guard cannot see: work that needs another account's quota skips it
        if (context.effective.get("workers.max_model") is None and decision.mode == router.MODE_SESSION
                and worker_mode in (WORKER_MODE_AUTO, WORKER_MODE_OPEN_TABS)
                and not is_other_account and requested is None and not reply_dispatch.is_reply_task(task)
                and not context.effective.get("workers.accounts_allowed")
                and not context.effective.assignments.resolve(task["kind"], "worker").is_set):
            open_worker = _choose_open_worker(args.runtime, str(context.project_info.root),
                                              ledger.busy_worker_refs(context.run, task["id"]))
            if open_worker is not None:
                return _handed_answer(context, task, decision, open_worker, args.role, args.allow_overlap)
            if worker_mode == WORKER_MODE_OPEN_TABS:
                return {**refusal_answer(context, Refusal("no_open_worker", {
                    "reason": "no detected runtime shows an idle tab of this repo"})), **decision_fields}
        full_seats: list = []
        local = None
        if decision.mode == router.MODE_SUBAGENT and not args.runtime and requested is None:
            local = local_first.find(context, task["kind"],
                                     lambda profile: _seat_problem(context, task["id"], profile, full_seats))
        if local:
            runtime, _choice, decision = local
            decision_fields.update(mode=decision.mode, route_reason=decision.reason)
            # The placement below looks at every profile again and notes the full ones itself
            full_seats = []
        else:
            runtime = _choose_runtime(args.runtime, decision.mode, context.effective.get("runtimes.preferred"),
                                      is_in_process_only=worker_mode == WORKER_MODE_SUBAGENT)
        if isinstance(runtime, Refusal):
            return {**refusal_answer(context, runtime), **decision_fields}
        placement = _choose_placement(context, task, runtime, args.successor_profile, requested, full_seats)
        if isinstance(placement, Refusal):
            return {**refusal_answer(context, placement), **decision_fields}
        answer = _started_answer(context, task, decision, runtime, placement, args.role, args.allow_overlap)
        return _with_full_seats(context, answer, full_seats)

    return in_run(args, lambda context: _released_when_refused(context, task_id, execute(context)))


def _with_full_seats(context: RunContext, answer: dict, full_seats: list) -> dict:
    """The task went to another profile because a model was full: the answer says who holds it and how to wait instead"""
    if not answer.get("ok"):
        return answer
    moved = [context.texts.text("dispatch.model_full_moved_on", profile=answer["profile"] or answer["model"],
                                reason=context.texts.text("refusal.model_seats_full", **text_params(full.details)))
             for full in full_seats]
    return {**answer, "warnings": [*moved, *answer.get("warnings", [])]} if moved else answer


def _released_when_refused(context: RunContext, task_id: str, answer: dict) -> dict:
    """A seat reserved along the way goes back when no worker is to be started"""
    if not answer.get("ok"):
        model_seats.release_pending(context.run_id, task_id)
    return answer


# Worker mode

def _worker_mode(effective: Effective) -> str:
    mode = effective.get("workers.mode")
    return mode if mode in (WORKER_MODE_AUTO, WORKER_MODE_OPEN_TABS, WORKER_MODE_SPAWN, WORKER_MODE_SUBAGENT) else WORKER_MODE_AUTO


def _worker_mode_refusal(worker_mode: str, route_mode: str) -> Optional[Refusal]:
    """subagent mode cannot give a task its own session"""
    if worker_mode == WORKER_MODE_SUBAGENT and route_mode == router.MODE_SESSION:
        return Refusal("worker_mode_mismatch", {"reason": "workers.mode is subagent, but the task needs its own agent session"})
    return None


@dataclass(frozen=True)
class _OpenWorker:
    """An idle open session that can take the task: its runtime and the reference its runtime gives it (a terminal handle)"""
    runtime: Runtime
    ref: str
    agent: Optional[str]
    title: Optional[str]


def _choose_open_worker(requested_name: Optional[str], repo_root: str, busy_refs: set) -> Optional[_OpenWorker]:
    """The first idle open session of a detected runtime that can take a handed task and holds none of this run's tasks
    (the named runtime only, when given)
    """
    for runtime in runtimes.detected():
        if not runtime.can_hand_to_open_worker or (requested_name and runtime.name != requested_name):
            continue
        for worker in runtime.open_workers(repo_root):
            if worker.get("ref") and worker["ref"] not in busy_refs:
                return _OpenWorker(runtime, worker["ref"], worker.get("agent"), worker.get("title"))
    return None


# Runtime

def _choose_runtime(requested_name: Optional[str], mode: str, preferred_name: Optional[str] = None,
                    is_in_process_only: bool = False) -> Union[Runtime, Refusal]:
    """The named runtime, else the setup's preferred one when it fits, else the caller's own runtime when it fits (a lead in
    a tab app starts workers there), else the first detected one that fits
    A task that needs its own session needs a session runtime; subagent mode keeps every worker in process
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
    usable = [runtime for runtime in runtimes.detected() if (runtime.is_separate_session or not needs_session)
              and not (is_in_process_only and runtime.is_separate_session)]
    if usable:
        caller = runtimes.caller_runtime()
        for wanted_name in (preferred_name, caller.name if caller and needs_session else None):
            match = next((runtime for runtime in usable if wanted_name and runtime.name == wanted_name), None)
            if match:
                return match
        return usable[0]
    wanted = "a separate agent session" if needs_session else "an agent runtime"
    return Refusal("runtime_unavailable", {"reason": f"no detected runtime of {', '.join(runtimes.names())} gives {wanted}"})


def _runtime_settings(effective: Effective, runtime: Runtime) -> dict:
    """The config section runtimes.<name> (empty when unset or not a mapping)"""
    settings = effective.get(f"runtimes.{runtime.name}")
    return {**(settings if isinstance(settings, dict) else {}),
            PERMISSIONS_SETTING: effective.get(f"workers.{PERMISSIONS_SETTING}")}


# Profile and model

@dataclass(frozen=True)
class _ProfilePlacement:
    """Where the worker will run: the choice (no profile for a sub-agent on an unknown lead account) and the runtime's name for it"""
    choice: router.Choice
    agent_name: str
    hint: Optional[str] = None

    @property
    def model_name(self) -> str:
        """provider:model > model (what the runtime's call takes)"""
        return _model_name_of(self.choice)


def _implementers(context: RunContext, task: dict) -> list:
    """provider:model of the workers whose tasks this one depends on"""
    models = []
    for task_id in task.get("depends_on") or []:
        earlier = ledger.get_task(context.run, task_id)
        if not isinstance(earlier, Refusal) and earlier.get("worker_model"):
            models.append(earlier["worker_model"])
    return models


def _requested_account(args, task: dict) -> Union[assign_choice.Requested, Refusal, None]:
    """--profile and --model as a request; a Refusal when they cannot hold (model alone, an existing agent, another machine)"""
    if not args.profile and not args.model:
        return None
    if not args.profile:
        return Refusal("bad_account_request", {"reason": "--model needs --profile: the account decides which models exist"})
    if args.session:
        return Refusal("bad_account_request", {"reason": "--session hands the task to an agent that already runs on its own account"})
    if task.get("machine"):
        return Refusal("bad_account_request", {"reason": f"the task runs on {task['machine']}, whose accounts are chosen there"})
    return assign_choice.Requested(args.profile, args.model)


def _choose_placement(context: RunContext, task: dict, runtime: Runtime, successor_profile: Optional[str],
                      requested: Optional[assign_choice.Requested] = None,
                      full_seats: Optional[list] = None) -> Union[_ProfilePlacement, Refusal]:
    """usage-guard rows and per-model go answers > profiles this runtime can use > profile and model > the runtime's name for it
    An in-process sub-agent runs on the lead's account: only its model is chosen (router.choose_subagent_model)
    requested: the account (and model) named at dispatch; used as it is, or refused, never swapped for another
    full_seats: gets the refusal of every model passed over because it was full
    """
    kind = task["kind"]
    if context.effective.assignments.problems:
        return Refusal("bad_assign", {"problems": context.effective.assignments.problems})
    refusal = router.unlimited_refusal(context.effective)
    if refusal:
        return refusal
    assignment = context.effective.assignments.resolve(kind, "worker" if runtime.is_separate_session else "subagent")
    lead_profile = _lead_profile(context.run)
    is_sub_agent = not runtime.is_separate_session
    named_unlimited = unlimited.find(context.effective, requested.profile) if requested else None
    if named_unlimited:
        return _requested_unlimited(context, task, runtime, named_unlimited, requested, assignment)
    unlimited_skipped: list = []
    full_seats = [] if full_seats is None else full_seats
    if not requested and not assignment.use and not is_sub_agent:
        # No quota to read: usage-guard is not asked, so a failing usage-guard or a stale login cannot block it
        unlimited_choice, unlimited_skipped = router.choose_unlimited(
            context.effective, kind, assignment.max_tier, runtime.can_run_unlimited,
            lambda profile: _seat_problem(context, task["id"], profile, full_seats))
        if unlimited_choice:
            return _placement_of(context, runtime, unlimited_choice, {}, assignment.hint)
    try:
        # A sub-agent with no known lead profile has no account to ask usage-guard about
        profiles, pick_answers = ([], {}) if is_sub_agent and not lead_profile else usage.read_status_and_picks(
            router.model_names_for_kind(context.effective, kind) + assign_choice.model_names(assignment)
            + ([assign.bare_model(requested.model)] if requested and requested.model else [])
            + [assign.bare_model(text.partition(":")[2]) for text in (context.effective.get("tiers") or {}).values()
               if assignment.max_tier and ":" in str(text)])
    except usage.UsageGuardError as error:
        return Refusal(error.code, {"detail": error.detail})
    candidates, skipped = _candidates_for_runtime(runtime, usage.with_go_models(profiles, pick_answers), lead_profile)
    skipped = [*unlimited_skipped, *skipped]
    assigned = None
    if requested:
        choice = assign_choice.choose_requested(context.effective, assignment, kind, requested, candidates,
                                                [row.profile_alias for row in profiles], lead_profile, successor_profile,
                                                skipped, _implementers(context, task))
        return choice if isinstance(choice, Refusal) else _placement_of(context, runtime, choice, pick_answers, assignment.hint)
    if assignment.use:
        allowed = context.effective.get("workers.accounts_allowed")
        usable = [profile for profile in candidates if is_sub_agent or not allowed or profile.profile_alias in allowed]
        assigned = assign_choice.choose(context.effective, assignment, usable, [row.profile_alias for row in profiles],
                                        lead_profile, successor_profile, _implementers(context, task))
    if assigned:
        choice = assigned
    elif is_sub_agent:
        choice = router.choose_subagent_model(context.effective, kind, candidates, lead_profile, successor_profile,
                                              assignment.max_tier)
    elif candidates:
        choice = router.choose_profile(context.effective, kind, candidates, lead_profile, successor_profile,
                                       assignment.max_tier)
    else:
        choice = Refusal("no_usable_profile", {"kind": kind, "tier": context.effective.get("kinds")[kind],
                                               "skipped": skipped or ["usage-guard lists no profile"]})
    if isinstance(choice, Refusal):
        # Nothing else can take it and a model seat is what is missing: waiting for the seat is the way, not a new account
        if full_seats and choice.code == "no_usable_profile":
            return Refusal(full_seats[0].code, {**full_seats[0].details, "skipped": [*skipped, *choice.details.get("skipped", [])]})
        # 상한 때문이면 계정 소진으로 바꾸지 않음 (안내가 "리셋 대기"가 되지 않게)
        if (choice.code == "no_usable_profile" and accounts.allowed(context.effective)
                and not router.is_ceiling_empty(context.effective, kind, assignment.max_tier)):
            return Refusal("accounts_exhausted", {"accounts": accounts.allowed(context.effective),
                                                  "skipped": [*skipped, *choice.details.get("skipped", [])]})
        if skipped and choice.code == "no_usable_profile":
            return Refusal(choice.code, {**choice.details, "skipped": [*skipped, *choice.details.get("skipped", [])]})
        return choice
    return _placement_of(context, runtime, choice, pick_answers, assignment.hint)


def _placement_of(context: RunContext, runtime: Runtime, choice: router.Choice, pick_answers: dict,
                  hint: Optional[str]) -> Union[_ProfilePlacement, Refusal]:
    """The choice kept inside the allowed accounts and the runtime's reach, with the runtime's name for the profile"""
    refusal = accounts.refusal(context.effective, choice.profile)
    if refusal:
        return refusal
    provider = choice.model.partition(":")[0]
    if not (runtime.can_run_unlimited if choice.is_unlimited else runtime.can_run)(provider):
        return Refusal("runtime_mismatch", {"reason": f"{runtime.name} cannot run {choice.model} (provider {provider})"})
    pick_candidate = usage.pick_candidate(pick_answers.get(_model_name_of(choice)), choice.profile)
    is_without_account = choice.is_unlimited and getattr(runtime, "can_start_unlimited_without_account", False)
    agent_name = "" if is_without_account else runtime.agent_name_for(pick_candidate, choice.profile)
    if agent_name is None:
        code = getattr(runtime, "profile_refusal_code", "no_runtime_profile")
        return Refusal(code, {"runtime": runtime.name, "profile": choice.profile})
    return _ProfilePlacement(choice, agent_name, hint)


def _seat_problem(context: RunContext, task_id: str, profile: unlimited.UnlimitedProfile, full_seats: list) -> Optional[str]:
    """Reserves the model's seat for the task; the reason when it is full (also kept in full_seats), None when taken or
    the model has no limit
    """
    seat = model_seats.seat_of(context.effective, profile)
    outcome = model_seats.reserve(context, seat, task_id) if seat else None
    if not isinstance(outcome, Refusal):
        return None
    full_seats.append(outcome)
    return context.texts.text("refusal.model_seats_full", **text_params(outcome.details))


def _requested_unlimited(context: RunContext, task: dict, runtime: Runtime, profile: unlimited.UnlimitedProfile,
                         requested: assign_choice.Requested, assignment: assign.Assignment) -> Union[_ProfilePlacement, Refusal]:
    """--profile names an unlimited profile: its own model and a tier it declares, or a Refusal (never another account)"""
    if requested.model and requested.model not in (profile.model, profile.qualified_model):
        return Refusal("bad_account_request", {"reason": f"{profile.alias} runs {profile.model} only"})
    kind = task["kind"]
    tier = unlimited.serving_tier(context.effective.get("kinds")[kind], assignment.max_tier)
    if tier not in profile.tiers:
        return Refusal("no_usable_profile", {"kind": kind, "tier": tier, "skipped": [
            f"{profile.alias}: unlimited profile serves {', '.join(profile.tiers)}, not {tier}"]})
    choice = router.Choice(profile.alias, profile.qualified_model, tier,
                           f"named with --profile {profile.alias}; unlimited profile, no subscription quota", is_unlimited=True)
    seat = model_seats.seat_of(context.effective, profile)
    reserved = model_seats.reserve(context, seat, task["id"]) if seat else None
    if isinstance(reserved, Refusal):
        return reserved
    return _placement_of(context, runtime, choice, {}, assignment.hint)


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
                    placement: _ProfilePlacement, role: str, allow_overlap: bool = False) -> dict:
    """Write the brief > build the call > keep the route reason on the task > answer with the call"""
    choice = placement.choice
    runtime_settings = _runtime_settings(context.effective, runtime)
    # A worker that cannot read an id of its own before the call returns gets one from dispatch
    agent_id = _assigned_agent_id(runtime, role, task["id"])
    repo_root = context.project_info.root
    lead = roster.who(context.run, LEAD_ROLE_NAME)
    is_reply_task = reply_dispatch.is_reply_task(task)
    placement_facts = brief.WorkerPlacement(
        runtime=runtime.name, profile=choice.profile, model=choice.model, checkpoint_dir=context.run / CHECKPOINTS_FOLDER_NAME,
        repo_root=repo_root, agent_id=agent_id, lead_agent_id=lead.agent_id if lead else None, hint=placement.hint,
        allow_overlap=allow_overlap)
    worker_brief = (reply_dispatch.reply_brief_for(context, task) if is_reply_task
                    else brief.build(task, context.effective, context.run_id, role, placement_facts,
                                      context.project_info.key))
    if isinstance(worker_brief, Refusal):
        return refusal_answer(context, worker_brief)
    worker_brief = run_rules.augment(context, task, worker_brief)
    brief_path = write_brief(context, task["id"], worker_brief)
    env = {SESSION_ENV_RUN: context.run_id, SESSION_ENV_ROLE: role, SESSION_ENV_TASK: task["id"]}
    # Title starts with the assigned agent id, or role and task id when the worker reads its own
    title_prefix = agent_id or f"{role} {task['id']}"
    title = brief.one_line(f"{title_prefix}: {task['title']}")
    # An unlimited profile's model is the agent's own id: it goes to the call unchanged
    model = placement.model_name if choice.is_unlimited else runtime.model_name_for(placement.model_name, runtime_settings)
    limit = run_rules.model_limit(context.effective, model)
    if limit:
        return limit
    call = runtime.spawn_call(BRIEF_POINTER_TEMPLATE.format(path=brief_path), placement.agent_name, model,
                              str(repo_root), env, title, runtime_settings, brief_path=str(brief_path),
                              provider=choice.model.partition(":")[0], effort=choice.effort or context.effective.get("workers.effort"))
    place = f"on {choice.profile} with {choice.model}" if choice.profile else f"with {choice.model} on the lead's account"
    route_reason = f"{decision.reason}; {runtime.name} {place} ({choice.reason})"
    recorded = ledger.record_route_reason(context.run, task["id"], route_reason, context.retry_policy(),
                                          placed={"worker_profile": choice.profile, "worker_model": choice.model,
                                                  "worker_effort": choice.effort or context.effective.get("workers.effort")},
                                          allow_overlap=allow_overlap)
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    summary_key = "dispatch.started" if choice.profile else "dispatch.started_on_lead_account"
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "kind": task["kind"], "mode": decision.mode, "role": role, "runtime": runtime.name, "agent_id": agent_id,
            "profile": choice.profile, "model": choice.model, "tier": choice.tier, "profile_reason": choice.reason,
            "route_reason": route_reason, "call": call, "brief_path": str(brief_path),
            "summary": context.texts.text(summary_key, task_id=task["id"], kind=task["kind"], runtime=runtime.name,
                                          profile=choice.profile, model=choice.model, brief_path=brief_path),
            "next": reply_dispatch.recording_steps(task["id"], role, runtime, choice.model, agent_id, allow_overlap) if is_reply_task
            else _next_after_call(task["id"], agent_id, runtime)}
    _, forbid_problem = brief.forbidden_commands(context.effective)
    warnings = [context.texts.text("dispatch.forbid_ignored", problem=forbid_problem)] if forbid_problem else []
    # Under workers.max_model an unpassed model was refused above; without a cap it still must not be silent
    if placement.model_name and not model:
        warnings.append(context.texts.text("dispatch.model_not_passed", model=choice.model, runtime=runtime.name))
    return _with_brief_size(context, answer, worker_brief, warnings)


def _with_brief_size(context: RunContext, answer: dict, worker_brief: str, warnings: list) -> dict:
    """The brief's size in bytes, and a warning when it is large enough to cost tokens on every start"""
    answer["brief_bytes"] = len(worker_brief.encode("utf-8"))
    if answer["brief_bytes"] > brief.BRIEF_WARNING_BYTES:
        warnings = [*warnings, context.texts.text("dispatch.brief_large", bytes=answer["brief_bytes"])]
    if warnings:
        answer["warnings"] = warnings
    return answer


def _handed_answer(context: RunContext, task: dict, decision: router.Route, open_worker: _OpenWorker, role: str,
                   allow_overlap: bool = False) -> dict:
    """An idle open tab takes the task on its own account and model: brief > handoff call > route reason"""
    runtime = open_worker.runtime
    agent_id = _assigned_agent_id(runtime, role, task["id"])
    repo_root = context.project_info.root
    lead = roster.who(context.run, LEAD_ROLE_NAME)
    worker_brief = brief.build(task, context.effective, context.run_id, role, brief.WorkerPlacement(
        runtime=runtime.name, checkpoint_dir=context.run / CHECKPOINTS_FOLDER_NAME, repo_root=repo_root, agent_id=agent_id,
        lead_agent_id=lead.agent_id if lead else None, allow_overlap=allow_overlap), context.project_info.key)
    worker_brief = run_rules.augment(context, task, worker_brief)
    brief_path = write_brief(context, task["id"], worker_brief)
    title = brief.one_line(f"{agent_id or role + ' ' + task['id']}: {task['title']}")
    call = runtime.handoff_call(str(brief_path), open_worker.ref, title)
    worker_label = brief.one_line(f"{open_worker.title or open_worker.ref} ({open_worker.agent or 'agent'})")
    route_reason = f"{decision.reason}; {runtime.name} open tab {worker_label} on its own account"
    recorded = ledger.record_route_reason(context.run, task["id"], route_reason, context.retry_policy(),
                                          worker_ref=open_worker.ref, allow_overlap=allow_overlap)
    if isinstance(recorded, Refusal):
        return refusal_answer(context, recorded)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "kind": task["kind"], "mode": decision.mode, "role": role, "runtime": runtime.name, "agent_id": agent_id,
            "open_worker": {"ref": open_worker.ref, "agent": open_worker.agent, "title": open_worker.title},
            "profile": None, "model": None, "route_reason": route_reason, "call": call, "brief_path": str(brief_path),
            "summary": context.texts.text("dispatch.handed_to_open_worker", task_id=task["id"], kind=task["kind"],
                                          runtime=runtime.name, worker=worker_label, brief_path=brief_path),
            "next": _next_after_call(task["id"], agent_id, runtime, runtime_ref=open_worker.ref)}
    return _with_brief_size(context, answer, worker_brief, [])


def _assigned_agent_id(runtime: Runtime, role: str, task_id: str) -> Optional[str]:
    """<role>-<task>-<random hex> for a runtime whose worker cannot read an id of its own; None when it reads its own"""
    return f"{role}-{task_id}-{secrets.token_hex(AGENT_ID_RANDOM_BYTES)}" if runtime.is_agent_id_assigned_by_dispatch else None


def _next_after_call(task_id: str, agent_id: Optional[str], runtime: Runtime, runtime_ref: Optional[str] = None) -> str:
    """Make the call; a worker with an assigned id is registered with its runtime reference, so send and reap reach it
    runtime_ref: known before the call (an open tab's own reference: stopping it then only asks, never closes the tab)
    """
    steps = f"make the call (call.tool with call.input) before the next dispatch; the worker claims {task_id} itself"
    if agent_id:
        kind = "session" if runtime.is_separate_session else "subagent"
        steps += (f"; then orchestra_cli.py agent register --parent <your agent id> --id {agent_id} --kind {kind} "
                  f"--runtime {runtime.name} --runtime-ref {quoted(runtime_ref) if runtime_ref else '<id the call returned>'}")
    return steps + "; orchestra_cli.py status shows it"


def write_brief(context: RunContext, task_id: str, worker_brief: str) -> Path:
    folder = temp_dir(SKILL_FOLDER_NAME)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / BRIEF_FILE_NAME_TEMPLATE.format(run_id=context.run_id, task_id=task_id)
    path.write_text(worker_brief, encoding="utf-8")
    return path


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add dispatch to the CLI parser (common holds --lang and --brief)"""
    from . import batch_dispatch  # imported here: batch_dispatch uses dispatch_one of this module
    run_option = run_option_parser()
    dispatch = commands_parser.add_parser("dispatch", parents=[common, run_option],
                                          help="start a worker for a task: runtime, profile, model, brief and the call to make")
    dispatch.add_argument("task_ids", nargs="*", metavar="task_id", help="ids of the tasks to start workers for")
    dispatch.add_argument("--task", dest="task_option", help="same as the task id argument (kept for older calls)")
    dispatch.add_argument("--runtime", help=f"runtime to use ({', '.join(runtimes.names())}); default: the first detected one that fits")
    dispatch.add_argument("--role", default=DEFAULT_WORKER_ROLE, help="role name of the worker (default: worker)")
    dispatch.add_argument("--workspaces-file", help="JSON from the requested remote list_workspaces call")
    dispatch.add_argument("--seat-file", help="reply of the requested seat helper on the other computer")
    dispatch.add_argument("--session", help="give the task to this existing agent (its agent id), sending only what is new to it")
    dispatch.add_argument("--allow-overlap", action="store_true",
                          help="start even when files overlap a running task (the same as claim --allow-overlap; also with --session)")
    dispatch.add_argument("--long", dest="is_long", action="store_true",
                          help="the work runs long or must outlive a lead handoff (then it needs its own session)")
    dispatch.add_argument("--needs-other-account", action="store_true",
                          help="the current account has no room (then it needs its own session on another account)")
    dispatch.add_argument("--profile", help="run the worker on this account (profile alias, e.g. codex:.codex); it must be inside the "
                                            "run's allowed accounts and usage-guard must say go, else the dispatch is refused")
    dispatch.add_argument("--model", help="model of the worker on --profile (e.g. gpt-5.5); default: the kind's tier model there")
    dispatch.add_argument("--successor-profile",
                          help="profile alias of the next lead; kept away from workers while reserve.lead is on")
    dispatch.set_defaults(handler=batch_dispatch.cmd_dispatch, lead_only=seat.always)
