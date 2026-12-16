"""assign test: who would get a piece of work now, and why each earlier entry was skipped. Starts nothing"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import assign, assign_choice, config, project, router, strings, usage
from .refusal import Refusal
from .run_context import text_params


def cmd_assign_test(args) -> dict:
    texts = strings.Strings(strings.language(args.lang))
    effective = config.load(project.detect(Path.cwd()))

    def refused(refusal: Refusal) -> dict:
        return {"ok": False, "code": refusal.code, "details": refusal.details,
                "summary": texts.text(f"refusal.{refusal.code}", **text_params(refusal.details))}

    if effective.assignments.problems:
        return refused(Refusal("bad_assign", {"problems": effective.assignments.problems}))
    refusal = router.kind_refusal(effective, args.kind)
    if refusal:
        return refused(refusal)
    assignment = effective.assignments.resolve(args.kind, args.role)
    skipped: list = []
    choice = None
    if assignment.use:
        try:
            profiles, answers = usage.read_status_and_picks(assign_choice.model_names(assignment))
        except usage.UsageGuardError as error:
            return refused(Refusal(error.code, {"detail": error.detail}))
        choice = assign_choice.choose(effective, assignment, usage.with_go_models(profiles, answers),
                                      [row.profile_alias for row in profiles], None, None, skipped=skipped)
        if isinstance(choice, Refusal):
            return refused(choice)
    chosen = {"profile": choice.profile, "model": choice.model, "effort": choice.effort} if choice else None
    who = f"{choice.profile} {choice.model}" if choice else texts.text("assign.tiers_way")
    return {"ok": True, "code": "ok", "kind": args.kind, "role": args.role, "entry": assignment.entry_id,
            "max_tier": assignment.max_tier, "hint": assignment.hint, "chosen": chosen, "skipped": skipped,
            "warnings": effective.assignments.warnings,
            "summary": texts.text("assign.result", kind=args.kind, role=args.role, who=who,
                                  ceiling=assignment.max_tier or "-", skipped="; ".join(skipped) or "-")}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    top = commands_parser.add_parser("assign", parents=[common], help="who does which work (orchestra.assign)")
    actions = top.add_subparsers(dest="assign_command", required=True)
    test = actions.add_parser("test", parents=[common], help="who would get this work now")
    test.add_argument("--kind", required=True)
    test.add_argument("--role", choices=assign.MATCH_ROLES, default="worker")
    test.set_defaults(handler=cmd_assign_test)
