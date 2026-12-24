"""Decide commands of orchestra_cli: add a question for the user, record the answer, list what is open
Runs against the current run (or --run); decisions.py keeps decisions.json and renders decisions.md
"""
from __future__ import annotations

import argparse
from . import blocking_questions, decisions, ledger, seat
from .brief import one_line
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .text_input import add_text_source, text_or_file

# Longest question shown in a summary line
SUMMARY_QUESTION_MAX_CHARACTERS = 100


# Commands

def cmd_decide_add(args) -> dict:
    """New question for the user, about a task or the whole run"""
    def execute(context: RunContext) -> dict:
        question = text_or_file(args.question, args.question_file)
        extra_context = text_or_file(args.context, args.context_file)
        for outcome in (question, extra_context):
            if isinstance(outcome, Refusal):
                return refusal_answer(context, outcome)
        if question is None or not question.strip():
            return refusal_answer(context, Refusal("bad_question"))
        if args.task_id is not None:
            task = ledger.get_task(context.run, args.task_id)
            if isinstance(task, Refusal):
                return refusal_answer(context, task)
        if args.decided_by == "lead":
            if not args.reason or not args.reason.strip():
                return {"ok": False, "code": "missing_reason", "summary": "A lead decision requires --reason"}
            key = decisions.record_lead(context.run, args.task_id, question.strip(), args.reason.strip())
            return {"ok": True, "code": "ok", "decision_id": key, "summary": f"{key} decided by lead"}
        decision_id = decisions.add(context.run, args.task_id, question.strip(), extra_context or "")
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "decision_id": decision_id, "task_id": args.task_id,
                "summary": context.texts.text("decision.added", decision_id=decision_id,
                                              question=one_line(question, SUMMARY_QUESTION_MAX_CHARACTERS)),
                "next": "ask the user (decisions.md lists it); record the answer with orchestra_cli.py decide answer"}

    return in_run(args, execute)


def cmd_decide_answer(args) -> dict:
    """The user's answer to an open decision"""
    def execute(context: RunContext) -> dict:
        text = text_or_file(args.text, args.text_file)
        if isinstance(text, Refusal):
            return refusal_answer(context, text)
        decision = decisions.answer(context.run, args.decision_id, text)
        if isinstance(decision, Refusal):
            return refusal_answer(context, decision)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "decision_id": decision["id"], "task_id": decision["task_id"], "status": decision["status"],
                "summary": context.texts.text("decision.answered", decision_id=decision["id"]),
                "next": "act on the answer (a message on the task flows again)"}

    return in_run(args, execute)


def cmd_decide_list(args) -> dict:
    """Open decisions, or every decision with --all"""
    def execute(context: RunContext) -> dict:
        rows = (decisions.list_all_decisions(context.run) if args.is_all
                else blocking_questions.ordered(context.run, decisions.list_open_decisions(context.run)))
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id,
                "decisions": rows, "summary": _list_summary(context, rows, args.is_all), "next": None}

    return in_run(args, execute)


def _list_summary(context: RunContext, rows: list, is_all: bool) -> str:
    if not rows:
        return context.texts.text("decision.none_all" if is_all else "decision.none_open")
    heading = context.texts.text("decision.listed_all" if is_all else "decision.listed_open", count=len(rows))
    lines = [f"- {row['id']} ({row.get('task_id') or 'run'}, {row.get('status')}): "
             f"{one_line(row.get('question'), SUMMARY_QUESTION_MAX_CHARACTERS)}"
             + (blocking_questions.words(row["blocks"]) if row.get("blocks") else "") for row in rows]
    return "\n".join([heading, *lines])


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add decide add, decide answer and decide list to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()
    decide = commands_parser.add_parser("decide", help="questions for the user: add, answer, list")
    decide_commands = decide.add_subparsers(dest="decide_command", required=True, parser_class=type(decide))

    add = decide_commands.add_parser("add", parents=[common, run_option], help="put a question for the user in decisions.md")
    add.add_argument("--task", dest="task_id", help="task the question is about (default: the whole run)")
    add_text_source(add, "question", "the question", is_required=True)
    add_text_source(add, "context", "what the user needs to know to answer", is_required=False)
    add.add_argument("--decided-by", choices=["lead"])
    add.add_argument("--reason")
    add.set_defaults(handler=cmd_decide_add, lead_only=lambda args, run: args.decided_by == "lead")

    digest = decide_commands.add_parser("digest", parents=[common, run_option], help="pending owner questions")
    digest.set_defaults(handler=cmd_decide_list, is_all=False)

    answer = decide_commands.add_parser("answer", parents=[common, run_option], help="record the user's answer")
    answer.add_argument("decision_id", help="decision id, e.g. d1")
    add_text_source(answer, "text", "the answer", is_required=True)
    answer.set_defaults(handler=cmd_decide_answer, lead_only=seat.always)

    list_parser = decide_commands.add_parser("list", parents=[common, run_option],
                                             help="open decisions (all of them with --all)")
    list_parser.add_argument("--all", dest="is_all", action="store_true", help="include answered decisions")
    list_parser.set_defaults(handler=cmd_decide_list)
