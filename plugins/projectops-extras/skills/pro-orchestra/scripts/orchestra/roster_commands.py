"""Roster commands of orchestra_cli: whois (who holds a role, who owns a session), agent register (lineage)
Each runs against the current run (or --run) and returns the JSON payload; the roster itself decides and refuses
"""
from __future__ import annotations

import argparse
from typing import Union

from . import leases, roster, runtimes, seat
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser, text_params


# Commands

def cmd_whois(args) -> dict:
    """Agent behind a role name, or behind a session id"""
    def execute(context: RunContext) -> dict:
        if args.role is not None:
            agent = roster.who(context.run, args.role)
            if agent is None:
                return refusal_answer(context, Refusal("unknown_role", {"role": args.role}))
            return _agent_answer(context, agent, "roster.whois_role", role=args.role)
        agent = roster.resolve_session(context.run, args.session_id)
        if agent is None:
            return refusal_answer(context, Refusal("unknown_session", {"session_id": args.session_id}))
        return _agent_answer(context, agent, "roster.whois_session")

    return in_run(args, execute)


def cmd_agent_register(args) -> dict:
    """Record a spawned sub-agent, session or job under its parent, with a lease"""
    def execute(context: RunContext) -> dict:
        lease_minutes = context.lease_minutes(args.lease_minutes)
        if not leases.is_valid_lease_minutes(lease_minutes):
            return refusal_answer(context, leases.bad_lease_refusal(lease_minutes))
        child = {"id": args.id, "kind": args.kind, "transcript": args.transcript, "role": args.role,
                 "runtime": args.runtime, "runtime_ref": args.runtime_ref, "profile": args.profile,
                 "worktree": args.worktree, "session_id": args.session_id,
                 "lease_until": leases.lease_end_text(lease_minutes)}
        outcome = roster.register_child(context.run, args.parent, child)
        return _agent_answer(context, outcome, "roster.registered", "orchestra_cli.py whois --session <session id>")

    return in_run(args, execute)


# Answers

def _agent_answer(context: RunContext, outcome: Union[roster.AgentRef, Refusal], summary_key: str,
                  next_step=None, **extra) -> dict:
    """The agent with a summary; extra adds answer keys (role)"""
    if isinstance(outcome, Refusal):
        return refusal_answer(context, outcome)
    answer = {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id}
    answer.update(extra)
    answer["agent"] = outcome.to_dict()
    answer.update({"summary": context.texts.text(summary_key, **text_params(outcome.to_dict())), "next": next_step})
    return answer


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add whois and agent register to the CLI parser (common holds --lang and --brief)"""
    run_option = run_option_parser()

    whois = commands_parser.add_parser("whois", parents=[common, run_option],
                                       help="who holds a role, or who a session belongs to")
    target = whois.add_mutually_exclusive_group(required=True)
    target.add_argument("--role", help="role name, e.g. lead")
    target.add_argument("--session", dest="session_id", help="session id bound by claim --session")
    whois.set_defaults(handler=cmd_whois)

    agent = commands_parser.add_parser("agent", help="agents of the run: register a spawned child")
    agent_commands = agent.add_subparsers(dest="agent_command", required=True, parser_class=type(agent))
    register_child = agent_commands.add_parser("register", parents=[common, run_option],
                                               help="record a sub-agent, session or job under its parent")
    register_child.add_argument("--parent", required=True, help="agent id or bound session id of the spawning agent")
    register_child.add_argument("--id", required=True, help="id of the new agent, session or job")
    register_child.add_argument("--kind", required=True, help="subagent, session or job")
    register_child.add_argument("--transcript", help="path of its transcript, when known")
    register_child.add_argument("--role", help="role name of the child, e.g. worker "
                                               "(whois, status and send find it by this role at once)")
    register_child.add_argument("--runtime", help=f"runtime that runs it ({', '.join(runtimes.names())})")
    register_child.add_argument("--runtime-ref", help="the id the runtime's own tool returned for it (for messages to reach it)")
    register_child.add_argument("--profile", help="account profile alias it runs on")
    register_child.add_argument("--worktree", help="folder it works in (a worker that takes over after it is lost starts there)")
    register_child.add_argument("--session", dest="session_id", help="its session id, when it has its own")
    register_child.add_argument("--lease-minutes", type=float,
                                help="how long the lease holds (default: the lease_minutes setting)")
    register_child.set_defaults(handler=cmd_agent_register, lead_only=seat.unless_own_child)
