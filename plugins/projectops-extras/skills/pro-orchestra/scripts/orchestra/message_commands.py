"""Send command of orchestra_cli: check a message against the reply and repeat rules, answer with the call that sends it
Runs against the current run (or --run); messages.py decides and refuses, nothing is sent here
"""
from __future__ import annotations

import argparse

from . import ledger, messages, seat
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .text_input import add_text_source, text_or_file



def cmd_send(args) -> dict:
    """Message > checked and counted > the runtime's send call for the agent to make"""
    def execute(context: RunContext) -> dict:
        closed_refusal = ledger.run_closed_refusal(context.run)
        if closed_refusal:
            return refusal_answer(context, closed_refusal)
        text = text_or_file(args.text, args.text_file)
        if isinstance(text, Refusal):
            return refusal_answer(context, text)
        outcome = messages.prepare(
            context.run, args.sender_role, args.receiver_role, args.kind, args.task_id, text,
            context.effective.get("loop_guard.max_messages_without_status_change"))
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        return _ready_answer(context, outcome, args.sender_role, args.receiver_role)

    return in_run(args, execute)


def _ready_answer(context: RunContext, outcome: dict, sender_role: str, receiver_role: str) -> dict:
    kind, task_id = outcome["kind"], outcome["task_id"]
    summary_key = "message.ready" if task_id else "message.ready_without_task"
    if outcome["is_held"]:
        summary_key = "message.held"
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "kind": kind,
              "task_id": task_id, "sender": sender_role, "receiver": receiver_role,
              "receiver_agent_id": outcome["receiver_agent_id"], "runtime": outcome["runtime"],
              "messages_since_status_change": outcome["messages_since_status_change"], "call": outcome["call"],
              "summary": context.texts.text(summary_key, kind=kind, task_id=task_id, sender=sender_role,
                                            receiver=receiver_role, runtime=outcome["runtime"]),
              "inbox_id": outcome["inbox_id"], "is_held": outcome["is_held"],
              "next": "nothing: the next lead reads it in its inbox" if outcome["is_held"]
              else f"make the call (call.tool with call.input); reply rule of {kind}: {messages.REPLY_RULES[kind]}"}
    if outcome["is_runtime_ref_hint_needed"]:
        answer["hint"] = context.texts.text("message.runtime_ref_hint", agent_id=outcome["receiver_agent_id"])
    if outcome["is_long_exchange"] and sender_role == messages.LEAD_ROLE_NAME:
        answer["warnings"] = [context.texts.text("message.long_exchange", task_id=task_id,
                                                 count=outcome["messages_since_status_change"])]
    if outcome["log_problem"]:
        answer["warnings"] = answer.get("warnings", []) + [context.texts.text("message.log_failed", problem=outcome["log_problem"])]
    return answer


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add send to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    send = commands_parser.add_parser("send", parents=[common, run_option],
                                      help="check a message to another session and get the call that sends it")
    send.add_argument("--from", dest="sender_role", required=True, help="role of the sender (lead, worker, ...)")
    send.add_argument("--to", dest="receiver_role", required=True,
                      help="role of the receiver (a worker sends to lead only)")
    send.add_argument("--kind", help="order, report, question, answer or handoff (no kind: refused as an acknowledgement)")
    send.add_argument("--agent-id", help="accepted as in claim and report; the sender is --from")
    send.add_argument("--task", dest="task_id", help="task the message is about (only a handoff may go without one)")
    add_text_source(send, "text", "the message text", is_required=True)
    send.set_defaults(handler=cmd_send, lead_only=seat.when_sent_by_lead)
