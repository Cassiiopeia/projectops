"""handover: one command that passes the lead (or one stopped worker's task) to a new session on another account
Lead: check the target account > write the handoff > start the successor with the lead's model > wait until it takes the seat
(its account must be the target one) > ask same-account workers to save. Any failure leaves the old lead seated.
--task tN: a worker confirmed stopped at its limit: give back its locks > start a new session for the task with its own model
"""
from __future__ import annotations

import argparse
import time

from . import (accounts, early_handover, ledger, lock_commands, lock_holders, roster, seat, session_model, statuses, store,
               successor, successor_claim, wait_owner)
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

DEFAULT_WAIT_MINUTES = 5.0
POLL_SECONDS = 3
SAVE_REQUEST = ("The lead is moving to another session. Save your state now (heartbeat with --checkpoint), "
                "then go on with your task.")
# An app.s heartbeats and schedules belong to an agent and only that agent can read them
HEARTBEAT_NOTE = "heartbeats and schedules of the old lead cannot be moved: the new lead makes its own"


def cmd_handover(args) -> dict:
    def execute(context: RunContext) -> dict:
        with seat.locked(context.run):
            refused = seat.refusal(context.run, args.term)
            if refused:
                return refusal_answer(context, refused)
            seat.mark_seen(context.run, args.term)
        return _move_task(context, args) if args.task else _move_lead(context, args)

    return in_run(args, execute)


def _refused(reason: str, **extra) -> dict:
    return {"ok": False, "code": "handover_refused", "summary": f"Nothing was moved: {reason}",
            "next": "orchestra_cli.py handover --dry-run", **extra}


# Lead

def _move_lead(context: RunContext, args) -> dict:
    run, root = context.run, store.root_of(context.run)
    holder = seat.holder_entry(run)
    lead = roster.agent_by_id(run, holder["agent_id"])
    chosen = successor.choose(context.effective, lead, args.to, is_lead_seat=True)
    if chosen is None:
        return _refused(f"{args.to or 'no allowed account'} has no room for a lead (usage-guard)")
    alias, provider, model, candidate = chosen
    # The new lead runs the model the old one runs, when the target account's provider has it
    current = session_model.of(run, root, lead.agent_id, holder)
    if current and current.startswith(provider):
        model = current
    tasks = ledger.list_tasks(run)
    held = [task for task in tasks if task["status"] in statuses.HELD_STATUSES]
    plan = {"to": alias, "model": model, "open_tasks": [f"{task['id']} {task['status']}" for task in held],
            "asked_to_save": [agent.agent_id for agent in _same_account_workers(run, lead, held)],
            "stopped_workers": [task["id"] for task in held if lock_holders.is_limit_stopped(run, task.get("agent_id"))],
            "not_moved": HEARTBEAT_NOTE}
    if args.dry_run:
        return {"ok": True, "code": "dry_run", "plan": plan,
                "summary": f"Would start a lead on {alias} ({model}) and wait {args.wait_min:g} min for it to take the seat",
                "next": "orchestra_cli.py handover" + (f" --to {args.to}" if args.to else "")}
    started = early_handover.start(run, root, context.effective, lead, chosen=(alias, provider, model, candidate),
                                   must_verify_account=True)
    if started is None:
        return _refused("a successor of this lead is already on its way")
    _, agent_id, problem = started
    if agent_id is None:
        return _refused(f"the successor did not start: {problem}")
    if not _wait_for_seat(run, lead.agent_id, agent_id, args.wait_min):
        early_handover.cancel(run, agent_id)
        runtime = successor.runtimes.starting_from_outside()
        if runtime:
            runtime.end_session(agent_id)
        return _refused(f"the successor on {alias} did not take the seat (wrong account, or no lead take in "
                        f"{args.wait_min:g} min); it was stopped and you are still the lead", successor=agent_id)
    saved = _ask_to_save(run, lead, held)
    summary = f"{alias} leads now ({agent_id}); {len(held)} open task(s) go on"
    return {"ok": True, "code": "ok", "successor": agent_id, "plan": plan, "told_to_save": saved, "summary": summary,
            "next": "tell the user the summary in one line and stop working as lead"
                    + (f"; then the new lead runs handover --task for {', '.join(plan['stopped_workers'])}"
                       if plan["stopped_workers"] else "")}


def _wait_for_seat(run, old_lead_id: str, successor_id: str, minutes: float) -> bool:
    deadline = time.time() + minutes * 60
    while True:
        holder = seat.holder_entry(run) or {}
        if holder.get("agent_id") != old_lead_id:
            return holder.get("agent_id") == successor_id
        claim = successor_claim.pending(run)
        # A refused lead take (wrong account) drops the claim: no reason to wait longer
        if not claim or claim.get("agent_id") != successor_id or time.time() >= deadline:
            return False
        time.sleep(POLL_SECONDS)


def _same_account_workers(run, lead, held: list) -> list:
    """Running workers on the old lead's account: they are near the same limit"""
    ids = {task.get("agent_id") for task in held if task["status"] in statuses.ACTIVE_STATUSES}
    agents = [roster.agent_by_id(run, agent_id) for agent_id in ids if agent_id]
    return [agent for agent in agents if agent and lead.profile and agent.profile == lead.profile
            and not lock_holders.is_limit_stopped(run, agent.agent_id)]


def _ask_to_save(run, lead, held: list) -> list:
    from .wait_commands import send_command

    return [agent.agent_id for agent in _same_account_workers(run, lead, held)
            if send_command(wait_owner.command_for(run, agent.agent_id, SAVE_REQUEST))]


# One stopped worker

def _move_task(context: RunContext, args) -> dict:
    run, root = context.run, store.root_of(context.run)
    task = ledger.get_task(run, args.task)
    if isinstance(task, Refusal):
        return refusal_answer(context, task)
    if task["status"] not in (*statuses.ACTIVE_STATUSES, statuses.STATUS_INTERRUPTED) or not task.get("agent_id"):
        return _refused(f"{args.task} is {task['status']}, not work a stopped worker holds")
    if task.get("handed_to"):
        return _refused(f"{args.task} was already handed to {task['handed_to']}")
    agent = roster.agent_by_id(run, task["agent_id"])
    if agent is None:
        return _refused(f"the worker {task['agent_id']} is not in the roster")
    state, why = lock_holders.verdict(run, agent.agent_id)
    if state != lock_holders.DEAD:
        return _refused(f"the worker is not confirmed stopped ({why})")
    if lock_holders.has_running_build(agent.agent_id):
        return _refused("a build of the stopped worker still runs")
    chosen = successor.choose(context.effective, agent, args.to)
    if chosen is None:
        return _refused(f"{args.to or 'no allowed account'} has no room for a worker (usage-guard)")
    plan = {"task": args.task, "to": chosen[0], "model": task.get("worker_model"), "old_worker": agent.agent_id,
            "why_stopped": why}
    if args.dry_run:
        return {"ok": True, "code": "dry_run", "plan": plan, "summary": f"Would give {args.task} to a new worker on {chosen[0]}",
                "next": f"orchestra_cli.py handover --task {args.task}"}
    released = lock_commands.release_stopped(run, context.run_id, agent.agent_id)
    agent_id, alias, problem = successor.start(run, root, context.effective, agent, f"worker-{args.task}", task,
                                               chosen=chosen)
    if agent_id is None:
        return _refused(f"the new worker did not start: {problem}", released_locks=released)
    ledger.mark_handed(run, args.task, agent_id)
    return {"ok": True, "code": "ok", "successor": agent_id, "plan": plan, "released_locks": released,
            "summary": f"{args.task} goes on with {agent_id} on {alias}", "next": f"orchestra_cli.py wait --worker {args.task}"}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    command = commands_parser.add_parser("handover", parents=[common, run_option_parser()],
                                         help="pass the lead, or a stopped worker's task, to another account in one step")
    command.add_argument("--task", help="move this task of a worker stopped at its limit instead of the lead")
    command.add_argument("--to", help="account alias to move to (default: the best one usage-guard allows)")
    command.add_argument("--dry-run", action="store_true", help="say what would happen and change nothing")
    command.add_argument("--wait-min", type=float, default=DEFAULT_WAIT_MINUTES,
                         help="how long the successor has to take the seat before the old lead keeps it")
    command.set_defaults(handler=cmd_handover)
