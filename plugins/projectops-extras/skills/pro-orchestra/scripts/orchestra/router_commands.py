"""Route command of orchestra_cli: inline or worker, which profile and model, and whether dispatch may start
Runs against the current run (or --run); the router decides, usage-guard answers go or stop per profile
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from . import local_first, model_seats, roster, router, unlimited, usage
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

# Gate > what to do about it
GATE_NEXT_STEPS = {
    router.GATE_LEAD_HANDOVER: "orchestra_cli.py lead check shows where the handover stands (save point: wait, then lead check again; "
                               "successor: it runs lead take); if lead check cannot run, orchestra_cli.py lead resume ends the "
                               "pause (the current lead any time, anyone once the save point's wait time has passed), then run route again",
    router.GATE_MEMORY_LOW: "wait for free memory on this machine (close other work), then run route again",
    router.GATE_LOAD_HIGH: "this machine is busy: wait for a running worker to finish, or move the task to another machine, then run route again",
    router.GATE_DISK_LOW: "free disk space on this machine (pro-disk-cleanup), then run route again",
    router.GATE_REVIEW_BACKLOG: "verify or fail the reported tasks first (orchestra_cli.py status lists them), then run route again",
    router.GATE_MAX_WORKERS: "wait for a running worker to report, or raise max_workers, then run route again",
}


# Command

def cmd_route(args) -> dict:
    """Inline or worker > for a worker: gates, then the profile and model usage-guard allows"""
    def execute(context: RunContext) -> dict:
        refusal = router.kind_refusal(context.effective, args.kind) or router.unlimited_refusal(context.effective)
        if refusal:
            return refusal_answer(context, refusal)
        decision = router.route(context.effective, args.kind, args.estimate, args.is_long, args.needs_other_account)
        decision_fields = {"kind": args.kind, "estimate": args.estimate, "mode": decision.mode,
                           "route_reason": decision.reason}
        if decision.mode == router.MODE_INLINE:
            return _inline_answer(context, decision_fields)
        gate_reasons = router.gates(context.run, context.effective, args.kind)
        local = None
        if decision.mode == router.MODE_SUBAGENT:
            local = local_first.find(context, args.kind, lambda profile: _no_room(context, profile))
        if local:
            _runtime, choice, decision = local
            decision_fields.update(mode=decision.mode, route_reason=decision.reason)
            return _worker_answer(context, decision_fields, choice, gate_reasons)
        try:
            choice = _choose(context, args.kind, decision.mode, args.successor_profile)
        except usage.UsageGuardError as error:
            return {**refusal_answer(context, Refusal(error.code, {"detail": error.detail})), **decision_fields}
        if isinstance(choice, Refusal):
            return {**refusal_answer(context, choice), **decision_fields}
        return _worker_answer(context, decision_fields, choice, gate_reasons)

    return in_run(args, execute)


def _choose(context: RunContext, kind: str, mode: str, successor_profile: Optional[str]):
    """Sub-agent: only a model, on the lead's account; own session: an unlimited profile that serves the kind, else the best
    profile and model across accounts
    """
    lead_profile = _lead_profile(context.run)
    if mode == router.MODE_SUBAGENT:
        # With no lead profile there is no account to ask usage-guard about
        candidates = usage.status_with_go(router.model_names_for_kind(context.effective, kind)) if lead_profile else []
        return router.choose_subagent_model(context.effective, kind, candidates, lead_profile, successor_profile)
    unlimited_choice, unlimited_skipped = router.choose_unlimited(context.effective, kind)
    if unlimited_choice:
        return unlimited_choice
    candidates = usage.status_with_go(router.model_names_for_kind(context.effective, kind))
    choice = router.choose_profile(context.effective, kind, candidates, lead_profile, successor_profile)
    if unlimited_skipped and isinstance(choice, Refusal) and choice.code == "no_usable_profile":
        return Refusal(choice.code, {**choice.details, "skipped": [*unlimited_skipped, *choice.details["skipped"]]})
    return choice


def _no_room(context: RunContext, profile: unlimited.UnlimitedProfile) -> Optional[str]:
    """Looks at the seat without taking it: route starts nothing"""
    seat = model_seats.seat_of(context.effective, profile)
    return "full" if seat and not model_seats.has_room(context, seat) else None


def _lead_profile(run: Path) -> Optional[str]:
    lead = roster.who(run, LEAD_ROLE_NAME)
    return lead.profile if lead else None


# Answers

def _inline_answer(context: RunContext, decision_fields: dict) -> dict:
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, **decision_fields,
            "summary": context.texts.text("route.inline", kind=decision_fields["kind"]),
            "next": "do the work yourself; add it to the ledger (orchestra_cli.py add) only if it must be tracked"}


def _worker_answer(context: RunContext, decision_fields: dict, choice: router.Choice, gate_reasons: list) -> dict:
    summary_key = "route.worker" if choice.profile else "route.worker_on_lead_account"
    summary_lines = [context.texts.text(summary_key, kind=decision_fields["kind"], mode=decision_fields["mode"],
                                        profile=choice.profile, model=choice.model)]
    if gate_reasons:
        gate_texts = ", ".join(context.texts.text(f"route.gate.{gate}") for gate in gate_reasons)
        summary_lines.append(context.texts.text("route.paused", reasons=gate_texts))
        next_step = GATE_NEXT_STEPS[gate_reasons[0]]
    else:
        placement = f"on {choice.profile} with {choice.model}" if choice.profile else f"with {choice.model}"
        next_step = (f"add the task if it is not in the ledger yet (orchestra_cli.py add --kind {decision_fields['kind']} ...), "
                     f"then start the worker {placement} and have it claim the task")
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, **decision_fields,
            "profile": choice.profile, "model": choice.model, "tier": choice.tier, "profile_reason": choice.reason,
            "gates": gate_reasons, "can_dispatch": not gate_reasons,
            "summary": "\n".join(summary_lines), "next": next_step}


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add route to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    route = commands_parser.add_parser("route", parents=[common, run_option],
                                       help="inline or worker, which profile and model, and whether dispatch may start")
    route.add_argument("--kind", required=True, help="task kind (decides the model tier), e.g. implement, verify, design")
    route.add_argument("--estimate", required=True, choices=router.ESTIMATES, help="size of the work")
    route.add_argument("--long", dest="is_long", action="store_true",
                       help="the work runs long or must outlive a lead handoff (then it needs its own session)")
    route.add_argument("--needs-other-account", action="store_true",
                       help="the current account has no room (then it needs its own session on another account)")
    route.add_argument("--successor-profile",
                       help="profile alias of the next lead; kept away from workers while reserve.lead is on")
    route.set_defaults(handler=cmd_route)
