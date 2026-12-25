"""Lead commands of orchestra_cli: lead check (pass the lead on?), lead take (become the lead), lead resume (end a pause), handoff
Each runs against the current run (or --run); succession.py decides, usage-guard answers go or stop per profile
"""
from __future__ import annotations

import argparse
import os
from typing import Optional

from . import standstill, accounts, caller_identity, early_handover, hook_marks, inbox, issue_proof, journal, lead_state, ledger, messages, notes, pace_forecast, package, presence, rearm, roster, runtimes, seat, start_records, stop_passes, successor_claim, succession, succession_policy, usage, watcher
from .caller_identity import agent_id_env_text, session_id_env_text
from .defaults import LEAD_ROLE_NAME
from .handoff import write_handoff
from .handover_message import CODEX_PROVIDER
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .runtimes.base import CONFIG_FOLDER_PREFIX
from .text_input import add_text_source, text_or_file

# Role of the user in the message log
USER_ROLE_NAME = "user"
KIND_HANDOFF = messages.KIND_HANDOFF
RESUME_COMMAND_TEXT = "orchestra_cli.py lead resume"
# Said with every answer that pauses dispatch: a lead that does not hand over must know how to lift it
KEEP_LEADING_TEXT = f"to keep leading here instead, {RESUME_COMMAND_TEXT} ends the dispatch pause"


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
                                      args.turns, transcript_bytes, args.model, has_model_data=bool(pick_answers),
                                      repo_root=context.project_info.root)
        watcher.ensure_started(context.run, context.effective)
        warnings += watcher.readiness_problems(context.run, context.effective)
        warnings += _no_room_warning(context, lead_profile, usage.with_go_models(profiles, pick_answers), bool(pick_answers))
        warnings += pace_forecast.record_and_warn(context.run, profiles, _has_other_room(
            context, lead_profile, usage.with_go_models(profiles, pick_answers), bool(pick_answers)))
        warnings += standstill.queue_lines()
        watcher.say_all_over_limit(context.run)
        # A wake-up nothing could deliver waits there
        return {**_check_answer(context, check, pick_answers, warnings),
                "unhandled_messages": len(inbox.unhandled(context.run))}

    return in_run(args, execute)


def _no_room_warning(context: RunContext, lead_profile, profiles: list, has_model_data: bool) -> list:
    """A successor is configured, but no other allowed account could take the lead right now"""
    if context.effective.get("lead.on_limit") != watcher.ON_LIMIT_SUCCESSOR or not profiles:
        return []
    if _has_other_room(context, lead_profile, profiles, has_model_data):
        return []
    return ["lead.on_limit is successor, but no other allowed account has room now"]


def _has_other_room(context: RunContext, lead_profile, profiles: list, has_model_data: bool) -> bool:
    """Another allowed account could take over from the lead's right now"""
    if not profiles:
        return False
    effective = context.effective
    lead = succession_policy.lead_of(effective, lead_profile, profiles, None)
    return bool(succession_policy.ranked_successors(
        succession_policy.policy_targets(effective, lead), lead, profiles, effective,
        has_model_data, effective.get("workers.accounts_allowed"), is_lead_seat=True))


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
              "resume_command": check.resume_command,
              "handoff_path": str(check.handoff_path) if check.handoff_path else None, "notes": list(check.notes),
              "summary": "\n".join(summary_lines)}
    agent_name = _successor_agent_name(check, pick_answers)
    answer["successor_agent_name"] = agent_name
    answer["next"] = _next_step(check, agent_name)
    if warnings:
        answer["warnings"] = warnings
    return answer


def _successor_agent_name(check: succession.Check, pick_answers: dict) -> Optional[str]:
    """The runtime's own name for the successor's profile (its provider or account name), from usage-guard's pick candidates"""
    runtime = runtimes.get(check.runtime) if check.runtime else None
    if runtime is None or not check.successor:
        return None
    # The pick for the successor's model first, then any other model's pick that lists the profile
    answers = ([pick_answers[check.model]] if check.model in pick_answers else []) + list(pick_answers.values())
    candidate = next((row for row in (usage.pick_candidate(answer, check.successor) for answer in answers) if row), {})
    name = runtime.agent_name_for(candidate, check.successor)
    # A config folder is how to start, not an agent's name
    return None if (name or "").startswith(CONFIG_FOLDER_PREFIX) else name


def _next_step(check: succession.Check, agent_name: Optional[str]) -> Optional[str]:
    if check.action == succession.ACTION_SUCCESSOR_STARTED:
        return f"start no other session and no new worker; stop working as lead once the successor runs lead take; {KEEP_LEADING_TEXT}"
    if check.action == succession.ACTION_CONTINUE:
        return f"{'follow message, then ' if check.message else ''}run lead check again at the next lead step"
    if check.action == succession.ACTION_SAVE_AND_WAIT:
        return ("follow message: start no new worker, let workers reach a checkpoint, run wait_command, then run lead check again "
                f"({KEEP_LEADING_TEXT})")
    if check.action == succession.ACTION_MANUAL_HANDOFF:
        return ("open a new session on the successor's profile yourself and give it message; the run waits for its lead take "
                f"(new dispatch stays paused until then; {KEEP_LEADING_TEXT})")
    place = f"the {check.runtime} agent {agent_name}" if agent_name else f"profile {check.successor or 'of this lead'} ({check.runtime})"
    return (f"start a new session on {place} with message as its first prompt, then stop working as lead; "
            f"new dispatch stays paused until its lead take runs; {KEEP_LEADING_TEXT}")


# lead take

def cmd_lead_take(args) -> dict:
    """The caller becomes the lead: roster, the handoff text, and the fixed notice about the old lead"""
    def execute(context: RunContext) -> dict:
        closed_refusal = ledger.run_closed_refusal(context.run)
        if closed_refusal:
            return refusal_answer(context, closed_refusal)
        reason_refusal = journal.text_refusal(args.reason, notes.NOTE_MAX_CHARACTERS) if args.reason else None
        if reason_refusal:
            return refusal_answer(context, reason_refusal)
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        entry = roster.agent_by_id(context.run, agent_id) if agent_id else None
        profile = accounts.own() or args.profile
        refusal = accounts.refusal(context.effective, profile or (entry.profile if entry else None))
        if refusal:
            return refusal_answer(context, refusal)
        # A successor the watcher started for another account than the one it runs on gives the term back
        started = start_records.started(agent_id)
        claim = successor_claim.pending(context.run) or {}
        # A successor of `handover` takes the seat only when its real account is seen to be the target one
        real = accounts.own()
        is_unverified = claim.get("agent_id") == agent_id and claim.get("must_verify_account") and started and real != started["alias"]
        if started and ((profile and profile != started["alias"]) or is_unverified):
            profile = (real or "unknown") if is_unverified else profile
            start_records.forget_wrong(agent_id, profile)
            early_handover.cancel(context.run, agent_id)
            return refusal_answer(context, Refusal("wrong_account", {"expected": started["alias"], "real": profile}))
        taken = succession.take(context.run, agent_id,
                                args.runtime or caller_identity.environment_runtime(), profile,
                                args.session_id or caller_identity.environment_session_id(), args.is_forced, args.reason,
                                context.effective.get("lease_minutes"))
        if isinstance(taken, Refusal):
            return refusal_answer(context, taken)
        watcher.ensure_started(context.run, context.effective)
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
                  "old_lead_message": notice, "term": taken.term, "package": package.render(context.run, presence.ended_workers(context.run)), "handoff_path": str(taken.handoff_path),
                  "summary": context.texts.text(summary_key, run_id=context.run_id, agent_id=lead.agent_id,
                                                profile=lead.profile or "?", previous=previous_id),
                  "next": "read package (details: handoff_path), then "
                          + (f"tell the user first: {notice}" if notice else "start work")}
        if args.is_forced and taken.previous_lead is not None:
            answer["stop_call"] = _stop_call(context, taken, args.reason)
            if answer["stop_call"]:
                answer["next"] += "; then make stop_call so the replaced lead stops now"
        stopped = standstill.lines(context.run)
        if stopped:
            answer = {"ok": True, "code": "ok", "standstill": stopped, **answer,
                      "summary": "\n".join([*stopped, answer["summary"]])}
        armed = rearm.waits_for(context)
        answer.update({key: value for key, value in armed.items() if value})
        if armed["waits_manual"]:
            answer["next"] += "; run each command of waits_manual as a background command, so its worker's end wakes you"
        warnings += watcher.readiness_problems(context.run, context.effective)
        warnings += _takeover_warnings(context, taken, args.session_id)
        if warnings:
            answer["warnings"] = warnings
            answer["summary"] += " Warning: " + "; ".join(warnings) + "."
        return answer

    return in_run(args, execute)


def _takeover_warnings(context: RunContext, taken: succession.Takeover, session_id: Optional[str]) -> list:
    """What the new lead cannot reach or does not have (another session than the old lead's)"""
    warnings = []
    unreachable = presence.in_process_tasks(context.run) if taken.previous_lead else []
    if unreachable:
        warnings.append(context.texts.text("succession.unreachable_workers", tasks=", ".join(unreachable)))
    session = runtimes.session_account()
    is_codex = bool(session) and session[0] == CODEX_PROVIDER
    if is_codex and not hook_marks.is_seen(session_id or caller_identity.environment_session_id()):
        warnings.append(context.texts.text("succession.no_hook_seen"))
    return warnings


def _stop_call(context: RunContext, taken: succession.Takeover, reason: Optional[str]) -> Optional[dict]:
    """The call that tells the replaced lead to stop; None when its runtime has no session to send to"""
    previous = taken.previous_lead
    runtime = runtimes.get(previous.runtime) if previous.runtime else None
    if runtime is None or not runtime.is_separate_session:
        return None
    ref = previous.runtime_ref or previous.agent_id
    # A send brings a closed session back; one that is not running needs no stop (its orders are refused anyway)
    if (runtime.live_states() or {}).get(ref) is False:
        return None
    text = context.texts.text("succession.stop_message", run_id=context.run_id,
                              agent_id=taken.lead.agent_id, reason=reason or "-")
    return stop_passes.grant(runtime.send_call(ref, text))


# lead note and inbox

def cmd_lead_note(args) -> dict:
    """Keep what only the lead knows for the next lead"""
    def execute(context: RunContext) -> dict:
        text = text_or_file(args.text, args.text_file)
        if isinstance(text, Refusal):
            return refusal_answer(context, text)
        links = _note_links(context, args)
        if isinstance(links, Refusal):
            return refusal_answer(context, links)
        note_id = notes.add(context.run, args.kind, text or "", *links)
        if isinstance(note_id, Refusal):
            return refusal_answer(context, note_id)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "note_id": note_id, "summary": context.texts.text("succession.noted", note_id=note_id, kind=args.kind)}

    return in_run(args, execute)


def _note_links(context: RunContext, args):
    """(task id, issue reference) of --task and --issue, or the refusal of one of them"""
    if args.task_id:
        task = ledger.get_task(context.run, args.task_id)
        if isinstance(task, Refusal):
            return task
    issue = issue_proof.reference_of(args.issue, context.project_info.root) if args.issue else None
    return issue if isinstance(issue, Refusal) else (args.task_id, issue)


def cmd_lead_note_done(args) -> dict:
    """Close a note; the entry itself stays"""
    def execute(context: RunContext) -> dict:
        refusal = notes.mark_done(context.run, args.note_id, args.proof)
        if refusal:
            return refusal_answer(context, refusal)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "note_id": args.note_id, "summary": context.texts.text("succession.note_done", note_id=args.note_id)}

    return in_run(args, execute)


def cmd_lead_inbox(args) -> dict:
    """The messages to the lead nobody said were handled"""
    def execute(context: RunContext) -> dict:
        watcher.say_all_over_limit(context.run)
        waiting = inbox.unhandled(context.run)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "messages": waiting, "summary": context.texts.text("succession.inbox", count=len(waiting)),
                "next": "handle each, then orchestra_cli.py lead inbox ack <id>..." if waiting else None}

    return in_run(args, execute)


def cmd_lead_inbox_ack(args) -> dict:
    """Mark messages as handled (only this closes them)"""
    def execute(context: RunContext) -> dict:
        marked = inbox.acknowledge(context.run, args.entry_ids)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "handled": marked, "summary": context.texts.text("succession.inbox_handled", count=len(marked))}

    return in_run(args, execute)


# lead resume

def cmd_lead_resume(args) -> dict:
    """End the dispatch pause: the lead any time, anyone after the recorded wait time (a pause nothing else can end)"""
    def execute(context: RunContext) -> dict:
        cleared = succession.resume(context.run, args.agent_id or caller_identity.known_agent_id(context.run))
        if isinstance(cleared, Refusal):
            return refusal_answer(context, cleared)
        summary = (context.texts.text("succession.resumed", state=cleared["state"], since=cleared.get("since") or "?")
                   if cleared else context.texts.text("succession.nothing_to_resume"))
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "cleared_state": cleared, "summary": summary,
                "next": "orchestra_cli.py lead check at the next lead step; new workers may start again"}

    return in_run(args, execute)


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
    check.set_defaults(handler=cmd_lead_check, lead_only=seat.always)

    take = lead_commands.add_parser("take", parents=[common, run_option],
                                    help="become the lead (first command of a successor): roster, handoff text, notice")
    take.add_argument("--agent-id", help=f"your agent id (default: {agent_id_env_text()})")
    take.add_argument("--session", dest="session_id", help=f"your session id (default: {session_id_env_text()})")
    take.add_argument("--runtime", help=f"runtime that runs you ({', '.join(runtimes.names())}; default: from the environment)")
    take.add_argument("--profile", help="account profile alias you run on")
    take.add_argument("--force", dest="is_forced", action="store_true",
                      help="take the lead although no handover names this session as the successor (the lead is gone)")
    take.add_argument("--reason", help="why a lead that is still active is forced out (needed then, and kept)")
    take.set_defaults(handler=cmd_lead_take)

    note = lead_commands.add_parser("note", parents=[common, run_option],
                                    help="keep what only the lead knows for the next lead")
    note.add_argument("--kind", help=f"one of {', '.join(notes.NOTE_KINDS)}")
    add_text_source(note, "text", "the note, one or two sentences (waiting: the user's own words)", is_required=False)
    note.add_argument("--task", dest="task_id", help="task that answers it")
    note.add_argument("--issue", help="issue that tracks it (URL, owner/repo#n or a number)")
    note.set_defaults(handler=cmd_lead_note, lead_only=seat.always)
    note_commands = note.add_subparsers(dest="note_command", parser_class=type(lead))
    done = note_commands.add_parser("done", parents=[common, run_option], help="mark a note as done")
    done.add_argument("note_id", help="id from lead note, e.g. n1")
    done.add_argument("--proof", help="what shows it is done (link or output, one sentence)")
    done.set_defaults(handler=cmd_lead_note_done, lead_only=seat.always)

    inbox_parser = lead_commands.add_parser("inbox", parents=[common, run_option],
                                            help="messages to the lead that are not handled yet")
    inbox_parser.set_defaults(handler=cmd_lead_inbox)
    inbox_commands = inbox_parser.add_subparsers(dest="inbox_command", parser_class=type(lead))
    ack = inbox_commands.add_parser("ack", parents=[common, run_option], help="mark messages as handled")
    ack.add_argument("entry_ids", nargs="+", help="ids from lead inbox, e.g. m1")
    ack.set_defaults(handler=cmd_lead_inbox_ack, lead_only=seat.always)

    resume = lead_commands.add_parser("resume", parents=[common, run_option],
                                      help="end the dispatch pause of a handover when lead check cannot (usage-guard down)")
    resume.add_argument("--agent-id", help=f"your agent id (default: {agent_id_env_text()})")
    resume.set_defaults(handler=cmd_lead_resume)

    handoff = commands_parser.add_parser("handoff", parents=[common, run_option],
                                         help="write handoff.md for a successor from the ledger, roster, decisions and messages")
    handoff.set_defaults(handler=cmd_handoff)
