"""lock take / release / list: things that exist once on this computer, shared by every run (computer_locks.py decides)"""
from __future__ import annotations

import argparse

from . import caller_identity, computer_locks, device_lock_bridge, proc, roster, runtimes, seat, store, strings
from .projectops_paths import work_dir
from .leases import bad_lease_refusal, is_valid_lease_minutes
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser


def cmd_take(args) -> dict:
    def execute(context: RunContext) -> dict:
        minutes = context.lease_minutes(args.minutes)
        if not is_valid_lease_minutes(minutes):
            return refusal_answer(context, bad_lease_refusal(minutes))
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        if not agent_id:
            return refusal_answer(context, Refusal("lock_needs_agent", {}))
        agent = roster.agent_by_id(context.run, agent_id)
        run_meta = store.read_json(context.run / store.RUN_FILE_NAME, {})
        name = device_lock_bridge.normalise_lock_name(args.name)
        # Ids pro-launch recognises the holder by: this shell's ids when the caller takes it for itself (a lead taking one for a worker
        # has other ids), and the session the roster bound to the holder
        own_ids = caller_identity.environment_ids()
        bound_session = agent.session_id if agent and agent.session_id else None
        is_for_caller = args.agent_id is None or args.agent_id in own_ids or bound_session in own_ids
        holder_session_ids = [*(own_ids if is_for_caller else []), *([bound_session] if bound_session else [])]
        holder = computer_locks.Holder(context.run_id, context.project_info.key, run_meta.get("name"), agent_id,
                                       (agent.runtime if agent else None) or caller_identity.environment_runtime(),
                                       tuple(dict.fromkeys(holder_session_ids)))
        # Check the pro-launch lease and write the lock in one step under the shared lock (pro-launch claims under it too)
        try:
            with device_lock_bridge.exclusive(_bridge_lock_path()):
                # A device that a pro-launch lease of another session holds is not taken (the same device, the same answer)
                leased = device_lock_bridge.blocking_launch_lease(_launch_ledger_path(), name, own_ids, proc.pid_alive)
                if leased:
                    return refusal_answer(context, Refusal("device_leased", leased))
                granted = computer_locks.take(name, holder, minutes, args.holder_observed)
        except device_lock_bridge.BridgeLockBusy as error:
            return refusal_answer(context, Refusal("device_check_busy", {"name": name, "reason": str(error)[:200]}))
        if isinstance(granted, Refusal):
            return _taken_answer(context, granted)
        next_text = f"use it, take it again to keep it longer, then: orchestra_cli.py lock release {name}"
        if not own_ids:
            # No id variable in this shell: pro-launch can only tell this session from others by an id it is given
            next_text += f"; export LAUNCH_SESSION={agent_id} first, or pro-launch treats you as another session and refuses the device"
        return {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "grant": granted["grant"],
                "lease_until": granted["lease_until"],
                "summary": context.texts.text("lock.taken", name=name, until=granted["lease_until"]), "next": next_text}

    return in_run(args, execute)


def _launch_ledger_path():
    """pro-launch device lease record: work/launch/_machine/device-claims.json"""
    return work_dir("launch").joinpath(*device_lock_bridge.LAUNCH_LEDGER_PARTS)


def _bridge_lock_path():
    """Machine-wide lock shared with pro-launch: work/launch/_machine/device-bridge.lock"""
    return work_dir("launch").joinpath(*device_lock_bridge.BRIDGE_LOCK_PARTS)


def _taken_answer(context: RunContext, refusal: Refusal) -> dict:
    answer = refusal_answer(context, refusal)
    if refusal.code == "lock_held":
        answer["next"] = "wait and take it again later; orchestra_cli.py lock list shows who holds it"
    elif refusal.code == "lock_stale":
        details = refusal.details
        runtime = runtimes.get(details["holder_runtime"]) if details["holder_runtime"] in runtimes.names() else None
        if runtime:
            answer["status_call"] = runtime.status_call(details["holder_agent"])
        answer["next"] = (("make status_call" if runtime else "look at the holder by hand")
                          + f"; only when it is gone or idle: lock take {details['name']} --holder-observed gone|idle")
    return answer


def cmd_release(args) -> dict:
    def execute(context: RunContext) -> dict:
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        is_lead = seat.is_holder(context.run, {value for value in (agent_id, caller_identity.environment_session_id()) if value})
        name = device_lock_bridge.normalise_lock_name(args.name)
        released = computer_locks.release(name, context.run_id, agent_id, is_lead)
        if isinstance(released, Refusal):
            return refusal_answer(context, released)
        waiting = released.get("waiting", [])
        return {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "waiting": waiting,
                "summary": context.texts.text("lock.released" if released else "lock.was_free", name=name),
                "next": None}

    return in_run(args, execute)


def cmd_list(args) -> dict:
    texts = strings.Strings(strings.language(args.lang))
    rows = computer_locks.held()
    lines = [texts.text("lock.row", name=row["name"], run=row["run_name"] or row["run_id"], agent=row["agent_id"],
                        until=row["lease_until"]) + (f" ({texts.text('lock.stale_mark')})" if row["is_stale"] else "")
             for row in rows]
    return {"ok": True, "code": "ok", "locks": rows, "summary": "\n".join(lines) or texts.text("lock.none"), "next": None}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add lock take/release/list to the CLI parser (common holds --lang and --brief)"""
    lock = commands_parser.add_parser("lock", help="things that exist once on this computer (real phone or simulator as device:<serial>, browser session, release)")
    lock_commands = lock.add_subparsers(dest="lock_command", required=True)
    run_option = run_option_parser()
    take = lock_commands.add_parser("take", parents=[common, run_option], help="hold it for some minutes, or see who does")
    take.add_argument("--minutes", type=float, help="how long (default: the lease_minutes setting)")
    take.add_argument("--holder-observed", choices=computer_locks.HOLDER_STATES,
                      help="for a stale lock only: what the holder's status call showed")
    take.set_defaults(handler=cmd_take)
    release = lock_commands.add_parser("release", parents=[common, run_option], help="give it back")
    release.set_defaults(handler=cmd_release)
    for command in (take, release):
        command.add_argument("name", help="what is locked (lowercased), e.g. device:<serial>, browser, release:<repo>")
        command.add_argument("--agent-id", help=f"your agent id (default: {caller_identity.agent_id_env_text()})")
    listing = lock_commands.add_parser("list", parents=[common], help="every lock held on this computer")
    # Taken like take/release so a lead can pass the same flags; a lock belongs to the computer, so every run's locks are listed
    listing.add_argument("--run", help="accepted like take and release; every lock on this computer is listed whatever the run")
    listing.set_defaults(handler=cmd_list)
