"""return, approve, extend and split of orchestra_cli: the ledger is written first, then the call that tells the worker
Running the same command again gives the same call, so a lost message can be sent again
"""
from __future__ import annotations

import argparse

from . import ledger, messages, review, roster, seat
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .text_input import text_or_file


def cmd_return(args) -> dict:
    def execute(context: RunContext) -> dict:
        text = text_or_file(None, args.points_file)
        outcome = text if isinstance(text, Refusal) else review.return_task(
            context.run, args.task_id, text, context.effective.get("review.max_rounds"), context.lease_minutes(None))
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        waiting = [point for point in outcome["points"] if point.get("pending")]
        message = "\n".join([f"Sent back (round {outcome['rounds']}). Fix these points:",
                             *[f"{point['n']}: {point['text']}" for point in waiting],
                             f"Then report {args.task_id} again with --answers-file: one line each, '1: done' or '1: not done - why'."])
        return _told(context, outcome, message, "review.returned", rounds=outcome["rounds"], count=len(waiting))

    return in_run(args, execute)


def cmd_approve(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = review.approve(context.run, args.task_id, context.lease_minutes(None))
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        return _told(context, outcome, f"Design of {args.task_id} is approved. Make the change, then report.", "review.approved")

    return in_run(args, execute)


def cmd_extend(args) -> dict:
    def execute(context: RunContext) -> dict:
        outcome = review.extend(context.run, args.task_id, args.minutes)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        return _answer(context, outcome, "review.extended", "orchestra_cli.py status", minutes=f"{outcome['minutes']:g}")

    return in_run(args, execute)


def cmd_split(args) -> dict:
    def execute(context: RunContext) -> dict:
        text = text_or_file(None, args.tasks_file)
        outcome = text if isinstance(text, Refusal) else review.split(context.run, args.task_id, text)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        task, parts = outcome["task"], outcome["parts"]
        names = ", ".join(f"{part['id']} {part['title']}" for part in parts)
        follow = f"dispatch {' / dispatch '.join(part['id'] for part in parts)} (one may go to the same worker)"
        if not outcome["was_held"]:
            answer = _answer(context, task, "review.split", f"orchestra_cli.py {follow}", parts=names)
        else:
            message = (f"{args.task_id} was split into: {names}. Keep what is finished (commit only if your order says so) and "
                       "stop; do not go on with the rest and do not report this task.")
            answer = _told(context, task, message, "review.split", parts=names)
            answer["next"] = f"{answer['next']}; then orchestra_cli.py {follow}"
        answer["parts"] = [{"id": part["id"], "title": part["title"], "scope": part["scope"]} for part in parts]
        return answer

    return in_run(args, execute)


def _answer(context: RunContext, task: dict, summary_key: str, next_step: str, **values) -> dict:
    return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "task_id": task["id"],
            "status": task["status"], "summary": context.texts.text(summary_key, task_id=task["id"], **values), "next": next_step}


def _told(context: RunContext, task: dict, message: str, summary_key: str, **values) -> dict:
    """The answer with the call that tells the task's worker; made once, then given back unchanged"""
    answer = _answer(context, task, summary_key, "make the call (call.tool with call.input)", **values)
    call = (task.get("sent") or {}).get("call")
    if call is None:
        prepared = messages.prepare(context.run, "lead", task.get("owner_role"), messages.KIND_ORDER, task["id"], message,
                                    context.effective.get("loop_guard.max_messages_without_status_change"))
        if not isinstance(prepared, Refusal):
            call = prepared["call"]
        if call is not None:
            review.record_call(context.run, task["id"], call)
            roster.refresh_agent_lease(context.run, task["agent_id"], task.get("lease_until"))
    if call is None:
        answer["message"] = message
        answer["next"] = "no call could be made: give the worker the text in message yourself, or run the same command again"
    answer["call"] = call
    return answer


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    run_option = run_option_parser()

    def command(name: str, handler, help_text: str):
        parser = commands_parser.add_parser(name, parents=[common, run_option], help=help_text)
        parser.add_argument("task_id")
        parser.set_defaults(handler=handler, lead_only=seat.always)
        return parser

    command("return", cmd_return, "send a reported task or a design back with numbered points (lead)").add_argument(
        "--points-file", required=True, help="one point per line: '1: what to change'")
    command("approve", cmd_approve, "approve a design: the worker may change code (lead)")
    command("extend", cmd_extend, "give a task with a time limit more minutes (lead)").add_argument(
        "--minutes", type=float, required=True, help="minutes on top of the limit or of what is already used")
    command("split", cmd_split, "cut a task into parts; dependants wait for all of them (lead)").add_argument(
        "--tasks-file", required=True, help="two or more lines: 'title | scope, scope'")
