"""Ledger commands of orchestra_cli: add, claim, heartbeat, report, verify, fail
Each runs against the current run (or --run) and returns the JSON payload; the ledger itself decides and refuses
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Union

from . import (inbox, app_state, priority, computer_locks, statuses, notes, journal, accounts, build_outputs, caller_identity, caller_run, data_review, worktree_offer, flows, git_source, group_commands, groups, issue_proof, ledger, model_seats, proof_files, replies, reply_dispatch, review, start_records,
               roster, runtimes, seat, unlimited, verify_proof, watcher)
from .defaults import DEFAULTS
from .leases import lease_end_text
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser, text_params
from .text_input import text_or_file

COMMIT_SHOWN_CHARACTERS = 12

# An unusable reply is asked for again until this many came from one worker
BAD_REPLIES_BEFORE_FAIL = 2
# fail > next step for each advice
FAIL_NEXT_STEPS = {
    ledger.ACTION_RETRY_SAME: "start a new worker for the same task on the same model",
    ledger.ACTION_RETRY_OTHER_MODEL: "start a new worker for the same task on another model (same tier or the next tier up)",
    ledger.ACTION_STOP_AND_ASK: "stop this task and ask the user (decisions) with the failure reasons",
}


# Commands

def cmd_add(args) -> dict:
    """New task from flags: title, kind, scope paths, dependencies"""
    def execute(context: RunContext) -> dict:
        flow = _flow_of(context, args)
        if isinstance(flow, Refusal):
            return refusal_answer(context, flow)
        outcome = group_commands.add_tasks(context, args)
        if args.priority and not isinstance(outcome, Refusal):
            for task in outcome if isinstance(outcome, list) else [outcome]:
                task["priority"] = priority.set_level(context.run, task["id"], args.priority)["priority"]
        if (args.hold or args.lock) and not isinstance(outcome, Refusal):
            names = [computer_locks.normalise_lock_name(name) for name in args.lock or []]
            for task in outcome if isinstance(outcome, list) else [outcome]:
                task.update(ledger.set_dispatch_marks(context.run, task["id"], args.hold or None, names))
        if isinstance(outcome, list):
            return _with_uncommitted_warning(context, args, _group_answer(context, outcome), outcome[0]["commit"])
        if not isinstance(outcome, Refusal) and reply_dispatch.is_reply_task(outcome):
            answer = _task_answer(context, outcome, "ledger.added", "orchestra_cli.py dispatch {task_id}")
            return _with_uncommitted_warning(context, args, answer, outcome["commit"])
        if flow and not isinstance(outcome, Refusal):
            return _flow_answer(context, outcome, flow)
        return _task_answer(context, outcome, "ledger.added",
                            "orchestra_cli.py claim {task_id} --role <role> --agent-id <id> --runtime <runtime>")

    return in_run(args, execute)


def cmd_hold(args) -> dict:
    """Keep a task back from workers.auto_next, or let it go again (--release)"""
    def execute(context: RunContext) -> dict:
        outcome = ledger.set_dispatch_marks(context.run, args.task_id, is_held=not args.release)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        state = "may be handed out again" if args.release else "is held back: auto next leaves it"
        return {"ok": True, "code": "ok", "run_id": context.run_id, "task_id": args.task_id,
                "summary": f"{args.task_id} {state}", "next": None}

    return in_run(args, execute)


def cmd_priority(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = priority.set_level(context.run, args.task_id, args.level)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        return {"ok": True, "code": "ok", "run_id": context.run_id, "task_id": args.task_id, "priority": args.level,
                "summary": f"{args.task_id} is now {args.level}", "next": None}

    return in_run(args, execute)


def _flow_of(context: RunContext, args) -> Union[dict, Refusal, None]:
    """The flow this task starts, checked before the task is added. None: a plain task"""
    name = flows.chosen(context.effective, context.project_info.root, args.flow, args.kind)
    if not name:
        return None
    if args.on or args.machine:
        return Refusal("flow_here_only", {"flow": name}) if args.flow else None
    issues = issue_proof.references_of(args.issue, group_commands.repo_folder(context))
    if isinstance(issues, Refusal):
        return issues
    # Flow commands name the first issue; every issue is checked on the last step
    issue = issues[0] if issues else None
    steps = flows.plan(context.effective, name, issue)
    if isinstance(steps, Refusal):
        return steps
    # The proof belongs to the last step: the first task is verified on its own work
    args.issue = None
    return {"name": name, "steps": steps, "issue": issue, "more_issues": issues[1:] or None}


def _flow_answer(context: RunContext, first: ledger.Task, flow: dict) -> dict:
    added = flows.add(context.run, first, flow["steps"], flow["issue"], context.effective.get("kinds", {}), flow["more_issues"])
    if isinstance(added, Refusal):
        return refusal_answer(context, added)
    answer = _task_answer(context, first, "ledger.added", "orchestra_cli.py dispatch {task_id}; verify it and the "
                          "command steps start by themselves")
    answer["flow"] = {"name": flow["name"], "steps": [{"task_id": task["id"], "step": task["step"],
                                                       "runs": "command" if task.get("command") else "worker"}
                                                      for task in added]}
    return answer


def _with_uncommitted_warning(context: RunContext, args, answer: dict, commit: str) -> dict:
    """Without --commit the lead may expect its current edits to be tested: say so when there are any"""
    folder = Path(args.repo).expanduser() if args.repo else group_commands.repo_folder(context)
    if not args.commit and git_source.has_uncommitted_changes(folder):
        answer["warnings"] = [*answer.get("warnings", []), context.texts.text("ledger.uncommitted", commit=commit[:COMMIT_SHOWN_CHARACTERS])]
    return answer


def cmd_claim(args) -> dict:
    """Worker takes a task (one winner when several claim at once); files and dependencies are checked"""
    def execute(context: RunContext) -> dict:
        # A task on a fresh clone is claimed by the lead for a worker that runs no command: not this process's account
        task = ledger.get_task(context.run, args.task_id)
        is_recorded_for_worker = not isinstance(task, Refusal) and reply_dispatch.is_reply_task(task)
        profile, model, correction = (args.profile, args.model, None) if is_recorded_for_worker else _real_account(context, args)
        mismatch = None if is_recorded_for_worker else _dispatched_elsewhere(context, args, profile)
        if mismatch:
            return refusal_answer(context, mismatch)
        refusal = accounts.refusal(context.effective, profile)
        if refusal:
            return refusal_answer(context, refusal)
        seat_refusal = _take_model_seat(context, args.task_id, args.agent_id, profile)
        if seat_refusal:
            return refusal_answer(context, seat_refusal)
        outcome = ledger.claim(context.run, args.task_id, args.role, args.agent_id, args.runtime, profile,
                               model, context.lease_minutes(args.lease_minutes), args.allow_overlap,
                               context.retry_policy(), args.session_id)
        if isinstance(outcome, Refusal):
            model_seats.release_pending(context.run_id, args.task_id)
        else:
            model_seats.mark_claimed(context, args.task_id, args.agent_id)
        if not isinstance(outcome, Refusal) and reply_dispatch.is_reply_task(outcome):
            outcome.pop(ledger.CHECKPOINT_PROBLEM_KEY, None)
            return _task_answer(context, outcome, "ledger.claimed",
                                "go on with other work until the runtime says the worker finished; then save its final reply to a file "
                                "unchanged and run orchestra_cli.py report {task_id} --reply-file <file>")
        # The claim stands even when its checkpoint folder could not be made: that is a warning, not a refusal
        problem = outcome.pop(ledger.CHECKPOINT_PROBLEM_KEY, None) if isinstance(outcome, dict) else None
        answer = _task_answer(context, outcome, "ledger.claimed",
                              "work on it; orchestra_cli.py heartbeat {task_id} --agent-id <id> at each step, "
                              "then report {task_id} --summary-file <file> --agent-id <id>")
        warnings = [correction] if correction and not isinstance(outcome, Refusal) else []
        if problem:
            warnings.append(context.texts.text("ledger.checkpoint_failed", task_id=args.task_id, problem=problem))
        if warnings:
            answer["warnings"] = warnings
        return answer

    return in_run(args, execute)


def _take_model_seat(context: RunContext, task_id: str, agent_id: str, profile_alias) -> Optional[Refusal]:
    """A worker on a capped model holds a seat before it may claim (dispatch reserved one, or it takes one now)"""
    profile = unlimited.find(context.effective, profile_alias) if profile_alias else None
    seat = model_seats.seat_of(context.effective, profile) if profile else None
    if seat is None:
        return None
    outcome = model_seats.reserve(context, seat, task_id)
    return outcome if isinstance(outcome, Refusal) else None


def _real_account(context: RunContext, args) -> tuple:
    """(account, model, note): what the claiming process runs on wins over what its brief said"""
    real = accounts.own()
    if not real or real == args.profile:
        return args.profile, args.model, None
    provider = real.partition(":")[0]
    model = args.model if not args.model or ":" not in args.model or args.model.startswith(f"{provider}:") else None
    note = context.texts.text("ledger.account_corrected", real=real, said=args.profile or "-") if args.profile else None
    return real, model, note


def _dispatched_elsewhere(context: RunContext, args, real_profile):
    """A dispatched worker that came up on another account than the one it was started for stops here
    A watcher successor comes up for its own provider: not counted for the cap, that provider is not picked again
    """
    started = start_records.started(args.agent_id)
    if started and real_profile and real_profile != started["alias"]:
        start_records.forget_wrong(args.agent_id, real_profile)
    task = next((item for item in ledger.list_tasks(context.run) if item["id"] == args.task_id), None)
    expected = started["alias"] if started else (task or {}).get("worker_profile")
    is_dispatched = bool(started) or (bool((task or {}).get("dispatched_at")) and expected == args.profile)
    if not is_dispatched or not real_profile or real_profile == expected:
        return None
    return Refusal("wrong_account", {"task_id": args.task_id, "expected": expected, "real": real_profile})


def _caller_agent_id(args, context: RunContext):
    """--agent-id, else the calling worker's own id (None for the lead: no owner check, as before)"""
    return args.agent_id or caller_run.worker_agent_id(context.run)


HEARTBEAT_TASK_KEYS = ("id", "status", "agent_id", "lease_until", "last_step")


def cmd_heartbeat(args) -> dict:
    def execute(context: RunContext) -> dict:
        lease_minutes = context.lease_minutes(args.lease_minutes)
        outcome = ledger.heartbeat(context.run, args.task_id, lease_minutes, _caller_agent_id(args, context), args.step)
        if not isinstance(outcome, ledger.Refusal) and outcome.get("agent_id"):
            # The agent's own roster lease (agent register) lives as long as its task lease
            roster.refresh_agent_lease(context.run, outcome["agent_id"], lease_end_text(lease_minutes))
        _say_over_limit(context, outcome)
        answer = _task_answer(context, outcome, "ledger.heartbeat",
                              "orchestra_cli.py report {task_id} --summary-file <file> --agent-id <id> when done")
        if isinstance(outcome, dict) and outcome.get("agent_id"):
            lost = computer_locks.pop_lost(context.run.name, outcome["agent_id"])
            if lost:
                answer["warnings"] = [*answer.get("warnings", []), app_state.lost_words(lost)]
        if "task" in answer:
            # Sent at every step: the order, metrics and results the worker already has stay out
            answer["task"] = {key: answer["task"].get(key) for key in HEARTBEAT_TASK_KEYS}
        return answer

    return in_run(args, execute)


def cmd_report(args) -> dict:
    def execute(context: RunContext) -> dict:
        if args.reply_file:
            return _report_reply(context, args)
        summary = None if args.design_file else text_or_file(args.summary, args.summary_file)
        if isinstance(summary, Refusal):
            return refusal_answer(context, summary)
        answers = text_or_file(None, args.answers_file)
        if isinstance(answers, Refusal):
            return refusal_answer(context, answers)
        if args.design_file:
            return _report_design(context, args, summary, answers)
        style = context.effective.style
        task = ledger.get_task(context.run, args.task_id)
        is_design_required = not isinstance(task, Refusal) and task["kind"] in [*style.design_first, *style.shared_design_first]
        paths = args.path or []
        _say_over_limit(context, task)
        outcome = ledger.report(context.run, args.task_id, summary, paths, _caller_agent_id(args, context), answers=answers,
                                files=proof_files.resolve(paths), is_design_required=is_design_required)
        _end_idle_agent_lease(context, outcome)
        return _task_answer(context, outcome, "ledger.reported",
                            "lead: review it, then orchestra_cli.py verify {task_id} (or fail {task_id} --reason <text>)")

    return in_run(args, execute)


def _report_design(context: RunContext, args, summary, answers) -> dict:
    text = text_or_file(None, args.design_file)
    outcome = text if isinstance(text, Refusal) else review.hand_in_design(
        context.run, args.task_id, text, _caller_agent_id(args, context), answers)
    _end_idle_agent_lease(context, outcome)
    return _task_answer(context, outcome, "review.designed",
                        "wait: the lead runs orchestra_cli.py approve {task_id} (or return {task_id} --points-file <file>)")


def _say_over_limit(context: RunContext, outcome) -> None:
    if not isinstance(outcome, Refusal):
        watcher.say_over_limit(context.run, outcome)


def _report_reply(context: RunContext, args) -> dict:
    """The final reply of a worker that cannot write here > its checked block on the task; an unusable one is asked for once more"""
    text = text_or_file(None, args.reply_file)
    task = ledger.get_task(context.run, args.task_id)
    refusal = next((found for found in (text, task) if isinstance(found, Refusal)), None)
    if refusal is None and not reply_dispatch.is_reply_task(task):
        refusal = Refusal("no_reply_task", {"task_id": task["id"]})
    if refusal:
        return refusal_answer(context, refusal)
    reply = replies.parse(text, task)
    if isinstance(reply, Refusal):
        return _bad_reply_answer(context, task, reply)
    outcome = ledger.report(context.run, args.task_id, replies.summary_of(reply), args.path or [], args.agent_id, reply)
    _end_idle_agent_lease(context, outcome)
    answer = _task_answer(context, outcome, "ledger.reported", _next_after_reply(task, reply))
    if not isinstance(outcome, Refusal):
        answer["outcome"] = reply["outcome"]
        if not reply["cleaned_up"]:
            answer["warnings"] = [context.texts.text("ledger.not_cleaned_up", task_id=args.task_id)]
    return answer


def _bad_reply_answer(context: RunContext, task: dict, refusal: Refusal) -> dict:
    answer = refusal_answer(context, refusal)
    if task["status"] not in ledger.ACTIVE_STATUSES:
        return answer
    problem = refusal.details["problem"]
    if ledger.count_bad_reply(context.run, task["id"]) < BAD_REPLIES_BEFORE_FAIL:
        answer["next"] = (f"ask that worker once for the block: orchestra_cli.py send --from lead --to {task['owner_role']} --kind order --task {task['id']} "
                          f"--text-file <file that says: {problem}; send only the JSON block again>, then report the new reply")
    else:
        answer["next"] = f"the worker could not give a usable block twice: orchestra_cli.py fail {task['id']} --reason-file <file> with that problem"
    return answer


def _next_after_reply(task: dict, reply: dict) -> str:
    if reply["outcome"] == replies.OUTCOME_BLOCKED:
        return ("the worker could not do the job: solve what not_done and checks name (or ask the user), then orchestra_cli.py fail {task_id} "
                "--reason-file <file> and dispatch it again, here or on a machine that can")
    group_id = groups.group_id_of(task)
    following = f"; after the last one orchestra_cli.py compare {group_id}" if group_id else ""
    if task.get("branch"):
        return "git fetch, review the pushed commit (result.reply), then orchestra_cli.py verify {task_id} or fail it" + following
    return "check the findings in the code, then orchestra_cli.py verify {task_id} (the job is done also when outcome is failed)" + following


def cmd_close_task(args) -> dict:
    """Lead closes an old task that nothing will report"""
    def execute(context: RunContext) -> dict:
        reason = text_or_file(args.reason, args.reason_file)
        refusal = reason if isinstance(reason, Refusal) else journal.text_refusal(reason, notes.NOTE_MAX_CHARACTERS)
        if refusal:
            return refusal_answer(context, refusal)
        outcome = ledger.close_task(context.run, args.task_id, args.closed_as, reason.strip(),
                                    caller_identity.known_agent_id(context.run), args.taken_by)
        _end_idle_agent_lease(context, outcome)
        answer = _task_answer(context, outcome, "ledger.task_closed", "orchestra_cli.py status")
        if not isinstance(outcome, Refusal):
            _handle_settled_reports(context, args.task_id, answer)
        return answer

    return in_run(args, execute)


def _handle_settled_reports(context: RunContext, task_id: str, answer: dict) -> None:
    """The task is accepted or cancelled now: its reports so far are done with; one that arrives later stays unread"""
    handled = inbox.handle_reports(context.run, {task_id})
    if handled:
        answer["inbox_handled"] = len(handled)


def cmd_verify(args) -> dict:
    def execute(context: RunContext) -> dict:
        task = ledger.get_task(context.run, args.task_id)
        return accept_task(context, args.task_id, task, args.seen, args.allow_identical, args.second_reader)

    return in_run(args, execute)


def accept_task(context: RunContext, task_id: str, task, seen, allow_identical=None, second_reader=None,
                is_evidence_optional: bool = False) -> dict:
    """verify and next: issue proof > file proof > reported to verified > what follows an accepted task
    task: the ledger record (or the refusal of looking it up); is_evidence_optional: an empty seen is recorded, not refused
    """
    # Asked outside the ledger lock: the check reads GitHub
    issue_warnings: list[str] = []
    if not isinstance(task, Refusal) and task.get("issue") and task["status"] == ledger.STATUS_REPORTED:
        refusal, issue_warnings = issue_proof.check_issues(task_id, [task["issue"], *(task.get("more_issues") or [])])
        if refusal:
            return refusal_answer(context, refusal)
    proof, warnings = None, []
    if not isinstance(task, Refusal) and task["status"] == ledger.STATUS_REPORTED:
        checked = verify_proof.check(context, task, seen, allow_identical)
        if isinstance(checked, Refusal):
            if not (is_evidence_optional and checked.code == "seen_required"):
                return refusal_answer(context, checked)
            checked = None, []
        proof, warnings = checked
    warnings = issue_warnings + list(warnings)
    outcome = ledger.verify(context.run, task_id, proof)
    _end_idle_agent_lease(context, outcome)
    answer = _task_answer(context, outcome, "ledger.verified", "orchestra_cli.py status")
    if not isinstance(outcome, Refusal):
        _handle_settled_reports(context, task_id, answer)
        started = flows.start_ready(context.run, group_commands.repo_folder(context),
                                    caller_identity.known_agent_id(context.run))
        if started:
            answer["started"] = started
            answer["next"] = "nothing to wait for: you are woken when a step fails or needs a worker"
    if not isinstance(outcome, Refusal):
        builds = build_outputs.removable(context.run, task_id)
        if builds:
            answer["build_outputs"] = builds
            warnings.append(f"{len(builds)} build folder(s) of this task can go: clean-builds --run {context.run_id} --apply")
    if not isinstance(outcome, Refusal) and not isinstance(task, Refusal):
        _check_after_verify(context, task, second_reader, answer, warnings)
    if warnings and not isinstance(outcome, Refusal):
        answer["warnings"] = warnings
    return answer


def _check_after_verify(context: RunContext, task: dict, second_reader, answer: dict, warnings: list) -> None:
    """Data change without a second reader > warning; closed issue with a clean worktree > removal offered"""
    worktree = build_outputs.worktree_of(context.run, task)
    unread = data_review.warning(worktree, task["id"], task.get("agent_id"), second_reader)
    if unread:
        warnings.append(unread)
    references = [value for value in (task.get("issue"), *(task.get("more_issues") or [])) if value]
    offered = worktree_offer.offer(worktree, references)
    if offered:
        answer["worktree_cleanup"] = offered
        warnings.append(worktree_offer.line(offered))


def cmd_fail(args) -> dict:
    """Record a failed attempt and answer with the retry advice"""
    def execute(context: RunContext) -> dict:
        reason = text_or_file(args.reason, args.reason_file)
        if isinstance(reason, Refusal):
            return refusal_answer(context, reason)
        advice = ledger.fail(context.run, args.task_id, reason, context.retry_policy(), _caller_agent_id(args, context))
        if isinstance(advice, ledger.Refusal):
            return refusal_answer(context, advice)
        _end_idle_agent_lease(context, ledger.get_task(context.run, args.task_id))
        action = advice["action"]
        answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "task_id": args.task_id, "status": ledger.STATUS_FAILED, "action": action,
                "attempts": advice["attempts"], "reason": advice["reason"], "failures": advice["failures"],
                "summary": context.texts.text(f"ledger.failed.{action}", task_id=args.task_id, attempts=advice["attempts"]),
                "next": FAIL_NEXT_STEPS[action]}
        return _with_seat_return(context, ledger.get_task(context.run, args.task_id), answer)

    return in_run(args, execute)


# Groups

def _group_answer(context: RunContext, tasks: list) -> dict:
    """The tasks of a new group, one per machine"""
    group_id = groups.group_id_of(tasks[0])
    missing = tasks[0]["group"]["missing_platforms"]
    rows = [{"id": task["id"], "machine": groups.machine_name(task), "status": task["status"]} for task in tasks]
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "group": group_id,
              "commit": tasks[0]["commit"], "members": rows, "missing_platforms": missing,
              "summary": context.texts.text("group.added", group=group_id, title=tasks[0]["title"],
                                            members=", ".join(f"{row['id']} {row['machine']}" for row in rows)),
              "next": f"orchestra_cli.py dispatch {' / dispatch '.join(row['id'] for row in rows)}, make every call before you wait, "
                      f"then orchestra_cli.py compare {group_id}"}
    if missing:
        answer["warnings"] = [context.texts.text("group.missing_platforms", platforms=", ".join(missing))]
    return answer


# Agent lease

def _end_idle_agent_lease(context: RunContext, outcome) -> None:
    """After report, verify or fail: the task's agent holds no other claimed or running task > its roster lease ends
    So the reaper never asks about a worker that finished and sits idle (runs after the ledger lock is released)
    """
    if isinstance(outcome, ledger.Refusal) or not outcome.get("agent_id"):
        return
    agent_id = outcome["agent_id"]
    holds_active_task = any(task.get("agent_id") == agent_id and task["status"] in ledger.ACTIVE_STATUSES
                            for task in ledger.list_tasks(context.run))
    if not holds_active_task:
        roster.end_agent_lease(context.run, agent_id)


# Answers

def _task_answer(context: RunContext, outcome: Union[ledger.Task, ledger.Refusal], summary_key: str,
                 next_step_template: str) -> dict:
    """The changed task with a summary; next_step_template may use {task_id}"""
    if isinstance(outcome, ledger.Refusal):
        return refusal_answer(context, outcome)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
              "task_id": outcome["id"], "status": outcome["status"], "task": outcome,
              "summary": context.texts.text(summary_key, **text_params(outcome)),
              "next": next_step_template.format(task_id=outcome["id"])}
    return answer if summary_key == "ledger.verified" else _with_seat_return(context, outcome, answer)


def _with_seat_return(context: RunContext, task, answer: dict) -> dict:
    """The worker is over but its seat on the other computer is still taken: name the call that gives it back"""
    if isinstance(task, ledger.Refusal) or not task.get("machine_seat") or task["status"] in statuses.HELD_STATUSES:
        return answer
    give_call = reply_dispatch.seat_give_call(context, task)
    if give_call:
        answer["seat_call"] = give_call
        answer["next"] = f"make seat_call (gives back the seat on {task.get('machine')}); then {answer['next']}"
    return answer


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add the six ledger commands to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    lease_help = "how long the lease holds without a heartbeat (default: the lease_minutes setting)"
    # Caller check for the commands a worker sends after claiming (dest agent_id, like claim's --agent-id)
    agent_option = argparse.ArgumentParser(add_help=False)
    agent_option.add_argument("--agent-id", "--agent", dest="agent_id",
                              help="agent id the task was claimed with; another agent is refused (not_owner)")

    add = commands_parser.add_parser("add", parents=[common, run_option], help="add a task to the run")
    add.add_argument("--title", required=True, help="one line: what the task does")
    add.add_argument("--kind", required=True,
                     help=f"task kind (decides the model tier): {', '.join(sorted(DEFAULTS['kinds']))}, or one from your config")
    add.add_argument("--scope", action="append",
                     help="path or folder the task touches, inside the repo (repeat for several; . is the whole repo)")
    add.add_argument("--depends-on", action="append", help="task id that must be verified first, g1 (the group passed) "
                                                             "or g1:finished (every machine answered); repeat for several")
    group_commands.add_work_options(add)
    add.add_argument("--flow", help="add the follow-up steps of a flow (deploy-first, hackathon, your own; none: a plain task)")
    add.add_argument("--priority", choices=priority.LEVELS, help="served first in lock queues and dispatch (default: normal)")
    add.set_defaults(handler=cmd_add, lead_only=seat.always)

    add.add_argument("--hold", action="store_true", help="auto next never hands this task out (release with hold --release)")
    add.add_argument("--lock", action="append",
                     help="lock the work needs, e.g. device:<serial> (repeat); auto next waits until it is free")
    hold = commands_parser.add_parser("hold", parents=[common, run_option], help="keep a task back from auto next")
    hold.add_argument("task_id")
    hold.add_argument("--release", action="store_true", help="let auto next take it again")
    hold.set_defaults(handler=cmd_hold, lead_only=seat.always)

    change_priority = commands_parser.add_parser("priority", parents=[common, run_option],
                                                 help="change a task's priority at any time; waiting queues follow")
    change_priority.add_argument("task_id")
    change_priority.add_argument("level", choices=priority.LEVELS)
    change_priority.set_defaults(handler=cmd_priority, lead_only=seat.always)

    claim = commands_parser.add_parser("claim", parents=[common, run_option], help="take a task as a worker")
    claim.add_argument("task_id")
    claim.add_argument("--role", required=True, help="role name of the worker")
    claim.add_argument("--agent-id", "--agent", dest="agent_id", required=True, help="id of the worker's agent")
    claim.add_argument("--session", dest="session_id",
                       help="session id of the worker: bound to its agent so the lineage hook finds the worker")
    claim.add_argument("--runtime", help=f"runtime that runs the worker ({', '.join(runtimes.names())})")
    claim.add_argument("--profile", help="account profile alias the worker runs on")
    claim.add_argument("--model", help="provider:model the worker runs")
    claim.add_argument("--lease-minutes", type=float, help=lease_help)
    claim.add_argument("--allow-overlap", action="store_true", help="claim even when files overlap a running task")
    claim.set_defaults(handler=cmd_claim)

    heartbeat = commands_parser.add_parser("heartbeat", parents=[common, run_option, agent_option],
                                           help="renew a task lease")
    heartbeat.add_argument("task_id")
    heartbeat.add_argument("--step", help="next safe step if this worker is interrupted")
    heartbeat.add_argument("--lease-minutes", type=float, help=lease_help)
    heartbeat.set_defaults(handler=cmd_heartbeat)

    report = commands_parser.add_parser("report", parents=[common, run_option, agent_option],
                                        help="hand in a task result")
    report.add_argument("task_id")
    summary_source = report.add_mutually_exclusive_group(required=True)
    summary_source.add_argument("--summary", help="up to 10 lines on what was done (shell characters in it run: prefer --summary-file)")
    summary_source.add_argument("--summary-file", help="file holding the summary text (up to 10 lines)")
    summary_source.add_argument("--design-file", help="design of at most 20 lines: the task waits for approve")
    summary_source.add_argument("--reply-file", help="file holding the final reply of a worker on another machine or in a group, unchanged")
    report.add_argument("--answers-file", help="after return: one line per point, '1: done' or '1: not done - why'")
    report.add_argument("--path", action="append", help="file the result is in (repeat for several)")
    report.set_defaults(handler=cmd_report)

    verify = commands_parser.add_parser("verify", parents=[common, run_option], help="accept a reported task (lead)")
    verify.add_argument("task_id")
    verify.add_argument("--seen", help="one line: what you looked at in the reported files")
    verify.add_argument("--allow-identical", help="why two reported pictures may be the same")
    verify.add_argument("--second-reader", help="agent that read the diff and did not write it (changes to user data)")
    verify.set_defaults(handler=cmd_verify, lead_only=seat.always)

    close_task = commands_parser.add_parser("close-task", parents=[common, run_option],
                                            help="end an old task no report will come for (lead)")
    close_task.add_argument("task_id")
    close_task.add_argument("--as", dest="closed_as", required=True, choices=statuses.CLOSED_AS)
    close_reason = close_task.add_mutually_exclusive_group(required=True)
    close_reason.add_argument("--reason", help="why (shell characters in it run: prefer --reason-file)")
    close_reason.add_argument("--reason-file", help="file holding the reason text")
    close_task.add_argument("--by", dest="taken_by", help="the task that took the result over")
    close_task.set_defaults(handler=cmd_close_task, lead_only=seat.always)

    fail = commands_parser.add_parser("fail", parents=[common, run_option, agent_option],
                                      help="record a failed attempt and get the retry advice")
    fail.add_argument("task_id")
    reason_source = fail.add_mutually_exclusive_group(required=True)
    reason_source.add_argument("--reason", help="why the attempt failed (shell characters in it run: prefer --reason-file)")
    reason_source.add_argument("--reason-file", help="file holding the reason text")
    fail.set_defaults(handler=cmd_fail, lead_only=seat.unless_task_worker)
