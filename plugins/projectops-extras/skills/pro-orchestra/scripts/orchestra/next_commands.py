"""next of orchestra_cli: accept a worker's current task and give it the next order in one call
Find the worker's task > accept it (verify checks) > add the new task > hand it to the same session > one send call
The verdict opens the worker's new brief; the same command again gives the same call and adds nothing
"""
from __future__ import annotations

import argparse
from typing import Optional, Union

from . import agent_ids, dispatch_commands, issue_proof, ledger, ledger_commands, session_dispatch
from .brief import one_line
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .statuses import CLAIMABLE_STATUSES, HELD_STATUSES, STATUS_DESIGNED, STATUS_REPORTED, STATUS_TODO, STATUS_VERIFIED
from .text_input import text_or_file

# A title taken from the first line of the order is cut here
TITLE_MAX_CHARACTERS = 80
# Task record: the answer that handed it over, given back when the same command runs again
HANDED_KEY = "handed"
# Task record: the verdict said with it; the same verdict and order again is a retried call
HANDED_VERDICT_KEY = "handed_verdict"
# The worker is done with the task and the lead has not sent anything new: a repeat must not accept it
FINISHED_STATUSES = (STATUS_REPORTED, STATUS_DESIGNED, STATUS_VERIFIED)
# A task the worker still has: working on it, or waiting for the lead
CURRENT_STATUSES = (*HELD_STATUSES, STATUS_REPORTED)


def cmd_next(args) -> dict:
    def execute(context: RunContext) -> dict:
        texts = [text_or_file(None, args.verdict_file), text_or_file(None, args.order_file)]
        refusal = next((text for text in texts if isinstance(text, Refusal)), None)
        if refusal:
            return refusal_answer(context, refusal)
        verdict, order = texts
        found = _current_task(context, args.ref)
        if isinstance(found, Refusal):
            return refusal_answer(context, found)
        agent_id, current = found
        repeated = _already_handed(context, agent_id, verdict, order)
        if isinstance(repeated, Refusal):
            return refusal_answer(context, repeated)
        if repeated:
            return repeated
        closed = None
        if current:
            closed = _accept(context, current, verdict, args.seen)
            if not closed["ok"]:
                return closed
        task = _new_task(context, args, current, order)
        if isinstance(task, Refusal):
            return refusal_answer(context, task)
        return _hand_over(context, args, agent_id, task, current, closed, verdict)

    return in_run(args, execute)


def _current_task(context: RunContext, ref: str) -> Union[tuple, Refusal]:
    """(agent id, the task it has now or None) from a task id, an agent id or a runtime reference"""
    tasks = ledger.list_tasks(context.run)
    named = next((task for task in tasks if task["id"] == ref), None)
    if named and not named.get("agent_id"):
        return Refusal("next_no_worker", {"task_id": ref, "status": named["status"]})
    agent_id, entry = session_dispatch.resolve_agent(context, named["agent_id"] if named else ref)
    # A session outside the ledger is taken on purpose; a mistyped task id must not become one
    if not named and not entry and ledger.TASK_ID_PATTERN.fullmatch(ref):
        return Refusal("unknown_task", {"task_id": ref})
    if entry and entry.get("role") == LEAD_ROLE_NAME:
        return Refusal("role_held", {"role": LEAD_ROLE_NAME, "agent_id": agent_id})
    if named:
        return agent_id, named if named["status"] in CURRENT_STATUSES else None
    held = [task for task in tasks if task["status"] in CURRENT_STATUSES and _is_of_agent(task, agent_id)]
    if len(held) > 1:
        return Refusal("next_many_tasks", {"agent_id": agent_id, "task_ids": [task["id"] for task in held]})
    return agent_id, held[0] if held else None


def _is_of_agent(task: dict, agent_id: str) -> bool:
    return bool(task.get("agent_id")) and agent_ids.expand(task["agent_id"]) == agent_ids.expand(agent_id)


def _already_handed(context: RunContext, agent_id: str, verdict: str, order: str) -> Union[dict, Refusal, None]:
    """This verdict and order already went to this worker: the stored answer while it works on it, a refusal once it is done"""
    for task in ledger.list_tasks(context.run):
        if not (task.get(HANDED_KEY) and task.get("order") == order and task.get(HANDED_VERDICT_KEY, verdict) == verdict
                and _is_of_agent(task, agent_id)):
            continue
        if task["status"] in HELD_STATUSES:
            return {**task[HANDED_KEY], "repeated": True}
        if task["status"] in FINISHED_STATUSES:
            return Refusal("next_already_handed", {"task_id": task["id"], "status": task["status"]})
    return None


def _accept(context: RunContext, task: dict, verdict: str, seen) -> dict:
    """The current task becomes verified; one whose report came outside the ledger is recorded as reported first"""
    if task["status"] == STATUS_DESIGNED:
        return refusal_answer(context, Refusal("next_design_waiting", {"task_id": task["id"]}))
    if task["status"] != STATUS_REPORTED:
        references = [value for value in (task.get("issue"), *(task.get("more_issues") or [])) if value]
        if references:
            refusal, _warnings = issue_proof.check_issues(task["id"], references)
            if refusal:
                return refusal_answer(context, refusal)
        reported = ledger.report(context.run, task["id"], f"accepted by the lead: {one_line(verdict)}", [], task["agent_id"])
        if isinstance(reported, Refusal):
            return refusal_answer(context, reported)
        task = reported
    return ledger_commands.accept_task(context, task["id"], task, seen, is_evidence_optional=True)


def _new_task(context: RunContext, args, current: Optional[dict], order: str) -> Union[dict, Refusal]:
    """A new todo task for the order; kind and scope default to the closed task's, the title to the order's first line
    A task left unclaimed by an earlier run of the same command is used again
    """
    left_over = next((task for task in ledger.list_tasks(context.run)
                      if task.get("order") == order and task["status"] == STATUS_TODO and not task.get("attempts")), None)
    if left_over:
        return left_over
    kind = args.kind or (current or {}).get("kind")
    scope = args.scope or (current or {}).get("scope")
    if not kind or not scope:
        return Refusal("next_needs_task_fields")
    issues = issue_proof.references_of(args.issue, context.project_info.root)
    if isinstance(issues, Refusal):
        return issues
    work = {"order": order, "repo": (current or {}).get("repo"),
            "issue": issues[0] if issues else None, "more_issues": issues[1:] if issues else None}
    title = args.title or one_line(order.splitlines()[0], TITLE_MAX_CHARACTERS)
    return ledger.add(context.run, title, kind, scope, [], valid_kinds=context.effective.get("kinds", {}),
                      work={key: value for key, value in work.items() if value})


def _hand_over(context: RunContext, args, agent_id: str, task: dict, current: Optional[dict], closed: Optional[dict],
               verdict: str) -> dict:
    """Claim the new task for the session and keep the answer on it"""
    ready = ledger.dispatchable_task(context.run, task["id"], context.retry_policy(), args.allow_overlap, agent_id)
    if isinstance(ready, Refusal) or ready["status"] not in CLAIMABLE_STATUSES:
        answer = refusal_answer(context, ready)
    else:
        about = f" ({current['id']})" if current else ""
        opening = f"Verdict on your last task{about}:\n{verdict}\n\n"
        answer = session_dispatch.assign(
            context, ready, agent_id, dispatch_commands.DEFAULT_WORKER_ROLE, args.runtime,
            lambda run_context, task_id, text: dispatch_commands.write_brief(run_context, task_id, opening + text),
            args.allow_overlap)
    if closed:
        answer["closed"] = {"task_id": current["id"], "evidence": args.seen or None,
                            **({"warnings": closed["warnings"]} if closed.get("warnings") else {})}
    if not answer["ok"]:
        answer["next"] = f"{task['id']} is added and waits: orchestra_cli.py dispatch {task['id']} --session {agent_id}"
        return answer
    lines = [context.texts.text("next.handed", task_id=task["id"], session=agent_id)]
    if closed:
        key = "next.closed" if args.seen else "next.closed_without_evidence"
        lines.insert(0, context.texts.text(key, task_id=current["id"]))
    answer["summary"] = " ".join(lines)
    ledger.change_task(context.run, task["id"], lambda kept, tasks: kept.update({HANDED_KEY: answer, HANDED_VERDICT_KEY: verdict}))
    return answer


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    parser = commands_parser.add_parser("next", parents=[common, run_option_parser()],
                                        help="accept a worker's current task and give it the next order in one call")
    parser.add_argument("ref", help="the worker: its current task id, its agent id or its runtime reference")
    parser.add_argument("--verdict", dest="verdict_file", required=True, help="file: what you say about its last work")
    parser.add_argument("--order", dest="order_file", required=True, help="file: the next order")
    parser.add_argument("--seen", help="what you looked at yourself; left out, the task is recorded as accepted without evidence")
    parser.add_argument("--kind", help="kind of the new task (default: the closed task's)")
    parser.add_argument("--scope", action="append", help="files of the new task (repeat; default: the closed task's)")
    parser.add_argument("--title", help="default: the first line of the order")
    parser.add_argument("--issue", action="append", help="GitHub issue of the new task (repeat)")
    parser.add_argument("--runtime", help="runtime that messages the session, when the run does not know it")
    parser.add_argument("--allow-overlap", action="store_true", help="hand over even when another task holds the same files")
    parser.set_defaults(handler=cmd_next)
