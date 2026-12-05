"""Lead commands of orchestra_cli: lead check (pass the lead on?), lead take (become the lead), lead resume (end a pause), handoff
Each runs against the current run (or --run); succession.py decides, usage-guard answers go or stop per profile
"""
from __future__ import annotations

import argparse
import os
from typing import Optional

from . import lead_state, messages, roster, runtimes, succession, succession_policy, usage
from .defaults import LEAD_ROLE_NAME
from .handoff import write_handoff
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

# Environment variables that name the session: Paseo sets the agent id, Claude Code the session id (the worker brief uses the same)
AGENT_ID_ENV = "PASEO_AGENT_ID"
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
CLAUDE_CODE_ENV = "CLAUDECODE"
# Runtime names (runtimes/ registry) for what the environment shows
PASEO_RUNTIME_NAME = "paseo"
CLAUDE_CODE_RUNTIME_NAME = "claude-code"
# Role of the user in the message log
USER_ROLE_NAME = "user"
KIND_HANDOFF = messages.KIND_HANDOFF
RESUME_COMMAND_TEXT = "orchestra_cli.py lead resume"


# lead check

def cmd_lead_check(args) -> dict:
    """Usage-guard rows and the config > continue, hand over to a successor, refresh, or save and wait"""
    def execute(context: RunContext) -> dict:
        warnings: list = []
        transcript_bytes = _transcript_bytes(context, args, warnings)
        lead = roster.who(context.run, LEAD_ROLE_NAME)
        lead_profile = args.profile or (lead.profile if lead else None)
        model_names = succession_policy.model_names_to_check(context.effective, args.model)
        try:
            profiles, pick_answers = usage.read_status_and_picks(model_names)
        except usage.UsageGuardError as error:
            # A refresh needs no usage reading, so it still goes ahead; the handoff point cannot be checked then
            if not succession.refresh_reason(context.effective, args.turns, transcript_bytes):
                return _with_resume_hint(context, refusal_answer(context, Refusal(error.code, {"detail": error.detail})))
            profiles, pick_answers = [], {}
            warnings.append(context.texts.text("succession.usage_unavailable", detail=error.detail))
        check = succession.lead_check(context.run, context.effective, lead_profile, usage.with_go_models(profiles, pick_answers),
                                      args.turns, transcript_bytes, args.model, has_model_data=bool(pick_answers))
        return _check_answer(context, check, pick_answers, warnings)

    return in_run(args, execute)


def _with_resume_hint(context: RunContext, answer: dict) -> dict:
    """While a handover pause is recorded, a lead check that cannot run must still say how the pause ends"""
    if lead_state.read_state(context.run) is None:
        return answer
    return {**answer, "summary": f"{answer['summary']} {context.texts.text('succession.resume_hint')}",
            "next": f"{answer.get('next')}; if it keeps failing, {RESUME_COMMAND_TEXT} ends the dispatch pause"}


def _transcript_bytes(context: RunContext, args, warnings: list) -> Optional[float]:
    """--transcript-bytes, else the size of the --transcript file (an unreadable file is a warning, not a failure)"""
    if args.transcript_bytes is not None or not args.transcript:
        return args.transcript_bytes
    try:
        return float(os.path.getsize(args.transcript))
    except OSError as error:
        warnings.append(context.texts.text("succession.transcript_unreadable", transcript_path=args.transcript,
                                           problem=error.strerror or type(error).__name__))
        return None


def _check_answer(context: RunContext, check: succession.Check, pick_answers: dict, warnings: list) -> dict:
    texts = context.texts
    successor = check.successor or texts.text("succession.same_account")
    summary_lines = [texts.text(f"succession.{check.action}", reason=check.reason, successor=successor, mode=check.mode,
                                model=check.model or "?", wait_command=check.wait_command or "")]
    if check.is_downgrade:
        summary_lines.append(texts.text("succession.downgrade", successor=successor, model=check.model))
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "action": check.action,
              "mode": check.mode, "trigger": check.trigger, "reason": check.reason, "successor": check.successor,
              "model": check.model, "runtime": check.runtime, "is_downgrade": check.is_downgrade,
              "lead_used_percent": check.lead_used_percent, "message": check.message, "wait_command": check.wait_command,
              "handoff_path": str(check.handoff_path) if check.handoff_path else None, "notes": list(check.notes),
              "summary": "\n".join(summary_lines)}
    agent_name = _successor_agent_name(check, pick_answers)
    answer["successor_agent_name"] = agent_name
    answer["next"] = _next_step(check, agent_name)
    if warnings:
        answer["warnings"] = warnings
    return answer


def _successor_agent_name(check: succession.Check, pick_answers: dict) -> Optional[str]:
    """The runtime's own name for the successor's profile (a Paseo provider), from usage-guard's pick candidates"""
    runtime = runtimes.get(check.runtime) if check.runtime else None
    if runtime is None or not check.successor:
        return None
    # The pick for the successor's model first, then any other model's pick that lists the profile
    answers = ([pick_answers[check.model]] if check.model in pick_answers else []) + list(pick_answers.values())
    candidate = next((row for row in (usage.pick_candidate(answer, check.successor) for answer in answers) if row), {})
    return runtime.agent_name_for(candidate, check.successor)


def _next_step(check: succession.Check, agent_name: Optional[str]) -> Optional[str]:
    if check.action == succession.ACTION_CONTINUE:
        return "run lead check again at the next lead step"
    if check.action == succession.ACTION_SAVE_AND_WAIT:
        return ("follow message: start no new worker, let workers reach a checkpoint, run wait_command, then run lead check again "
                f"({RESUME_COMMAND_TEXT} ends the pause if usage-guard keeps failing)")
    if check.action == succession.ACTION_MANUAL_HANDOFF:
        return ("open a new session on the successor's profile yourself and give it message; the run waits for its lead take "
                "(new dispatch stays paused until then)")
    place = f"the {check.runtime} agent {agent_name}" if agent_name else f"profile {check.successor or 'of this lead'} ({check.runtime})"
    return (f"start a new session on {place} with message as its first prompt, then stop working as lead; "
            "new dispatch stays paused until its lead take runs")


# lead take

def cmd_lead_take(args) -> dict:
    """The caller becomes the lead: roster, the handoff text, and the fixed notice about the old lead"""
    def execute(context: RunContext) -> dict:
        taken = succession.take(context.run, args.agent_id or _environment_agent_id(), args.runtime or _environment_runtime(),
                                args.profile, args.session_id or os.environ.get(SESSION_ID_ENV) or None, args.is_forced)
        if isinstance(taken, Refusal):
            return refusal_answer(context, taken)
        lead = taken.lead
        notice = None
        warnings: list = []
        if taken.previous_lead is not None:
            notice = context.texts.text("succession.old_lead_message", session=lead.session_id or lead.agent_id,
                                        profile=lead.profile or "?")
            log_problem = messages.log_notice(context.run, LEAD_ROLE_NAME, USER_ROLE_NAME, KIND_HANDOFF, notice)
            if log_problem:
                warnings.append(context.texts.text("message.log_failed", problem=log_problem))
        summary_key = "succession.taken_over" if taken.previous_lead else "succession.taken"
        previous_id = taken.previous_lead.agent_id if taken.previous_lead else ""
        answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                  "agent": lead.to_dict(), "previous_lead": taken.previous_lead.to_dict() if taken.previous_lead else None,
                  "old_lead_message": notice, "handoff": taken.handoff_text, "handoff_path": str(taken.handoff_path),
                  "summary": context.texts.text(summary_key, run_id=context.run_id, agent_id=lead.agent_id,
                                                profile=lead.profile or "?", previous=previous_id),
                  "next": "read the handoff, run orchestra_cli.py status, then "
                          + (f"tell the user first: {notice}" if notice else "start work")}
        if warnings:
            answer["warnings"] = warnings
        return answer

    return in_run(args, execute)


# lead resume

def cmd_lead_resume(args) -> dict:
    """End the dispatch pause: the lead any time, anyone after the recorded wait time (a pause nothing else can end)"""
    def execute(context: RunContext) -> dict:
        cleared = succession.resume(context.run, args.agent_id or _environment_agent_id())
        if isinstance(cleared, Refusal):
            return refusal_answer(context, cleared)
        summary = (context.texts.text("succession.resumed", state=cleared["state"], since=cleared.get("since") or "?")
                   if cleared else context.texts.text("succession.nothing_to_resume"))
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "cleared_state": cleared, "summary": summary,
                "next": "orchestra_cli.py lead check at the next lead step; new workers may start again"}

    return in_run(args, execute)


def _environment_agent_id() -> Optional[str]:
    """The Paseo agent id, else the Claude Code session id (the same ids the worker brief names)"""
    return os.environ.get(AGENT_ID_ENV) or os.environ.get(SESSION_ID_ENV) or None


def _environment_runtime() -> Optional[str]:
    """paseo when the session is a Paseo agent, claude-code when it is Claude Code alone, else unknown"""
    if os.environ.get(AGENT_ID_ENV):
        return PASEO_RUNTIME_NAME
    return CLAUDE_CODE_RUNTIME_NAME if os.environ.get(CLAUDE_CODE_ENV) or os.environ.get(SESSION_ID_ENV) else None


# handoff

def cmd_handoff(args) -> dict:
    """Write handoff.md from the ledger, roster, decisions and message log"""
    def execute(context: RunContext) -> dict:
        path = write_handoff(context.run)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "handoff_path": str(path),
                "summary": context.texts.text("succession.handoff_written", run_id=context.run_id, handoff_path=path),
                "next": "orchestra_cli.py lead check says when to pass the lead on"}

    return in_run(args, execute)


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add lead check, lead take and handoff to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()

    lead = commands_parser.add_parser("lead", help="the lead role: is it time to pass it on, take it over")
    lead_commands = lead.add_subparsers(dest="lead_command", required=True, parser_class=type(lead))

    check = lead_commands.add_parser("check", parents=[common, run_option],
                                     help="at each lead step: continue, hand over, refresh, or save and wait")
    check.add_argument("--profile", help="the lead's profile alias (default: the lead in the roster)")
    check.add_argument("--model", help="the lead's model, provider:model or a short name (default: the top tier's model)")
    check.add_argument("--turns", type=float, help="how many steps the lead has taken in this session")
    check.add_argument("--transcript-bytes", type=float, help="size of the lead's transcript in bytes")
    check.add_argument("--transcript", help="the lead's transcript file; its size is used when --transcript-bytes is not given")
    check.set_defaults(handler=cmd_lead_check)

    take = lead_commands.add_parser("take", parents=[common, run_option],
                                    help="become the lead (first command of a successor): roster, handoff text, notice")
    take.add_argument("--agent-id", help=f"your agent id (default: ${AGENT_ID_ENV}, else ${SESSION_ID_ENV})")
    take.add_argument("--session", dest="session_id", help=f"your session id (default: ${SESSION_ID_ENV})")
    take.add_argument("--runtime", help="runtime that runs you (default: paseo or claude-code, from the environment)")
    take.add_argument("--profile", help="account profile alias you run on")
    take.add_argument("--force", dest="is_forced", action="store_true",
                      help="take the lead although no handover names this session as the successor (the lead is gone)")
    take.set_defaults(handler=cmd_lead_take)

    resume = lead_commands.add_parser("resume", parents=[common, run_option],
                                      help="end the dispatch pause of a handover when lead check cannot (usage-guard down)")
    resume.add_argument("--agent-id", help=f"your agent id (default: ${AGENT_ID_ENV}, else ${SESSION_ID_ENV})")
    resume.set_defaults(handler=cmd_lead_resume)

    handoff = commands_parser.add_parser("handoff", parents=[common, run_option],
                                         help="write handoff.md for a successor from the ledger, roster, decisions and messages")
    handoff.set_defaults(handler=cmd_handoff)
