"""lock take / release / list: things that exist once on this computer, shared by every run (computer_locks.py decides)"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import app_state, priority, caller_identity, computer_locks, device_lock_bridge, idle_command, job_object, ledger, leases, lock_holders, model_seats, proc, roster, runtimes, seat, stops, store, strings, watcher
from .projectops_paths import work_dir
from .leases import bad_lease_refusal, has_passed, is_valid_lease_minutes
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser


# Names of the locks this process tree already runs under: a nested `lock run` of one just runs its command
RUNNING_UNDER_VARIABLE = "PROJECTOPS_LOCK_RUN"
# lock wait: seconds between looks, minutes before giving up, refusals worth waiting through
WAIT_POLL_SECONDS = 5
WAIT_DEFAULT_MINUTES = 120
# What a device lock is taken to need when the holder states nothing
DEVICE_EXPECTED_MINUTES = 20
# lock list names a phone as unused from this many minutes on
UNUSED_SHOWN_MINUTES = 5
WAITABLE_CODES = ("lock_held", "lock_stale", "lock_queued", "device_check_busy", "device_leased")


def cmd_take(args) -> dict:
    return in_run(args, lambda context: _take(context, args, False))


def cmd_wait(args) -> dict:
    """Blocks until the lock is this agent's: the wake-up of a harness background command, with no model call in between"""
    return in_run(args, lambda context: _wait(context, args))


def _wait(context: RunContext, args) -> dict:
    """Waits in the queue; leaving it without the lock (time ran out, the process was asked to end) is said to the session"""
    def interrupt(*_signal) -> None:
        raise KeyboardInterrupt

    names = [value for value in ("SIGTERM", "SIGHUP") if hasattr(signal, value)]
    previous = {value: signal.signal(getattr(signal, value), interrupt) for value in names}
    name = computer_locks.normalise_lock_name(args.name)
    agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
    # A place kept from an earlier wait counts from when it was first queued
    queued = [since for lock, since in computer_locks.waiting_of(context.run_id, agent_id) if lock == name] if agent_id else []
    waiting_since = min(queued, default=time.time())
    args.wait_started = time.time()
    try:
        answer = _look_until_taken(context, args)
    except KeyboardInterrupt:
        answer = {"ok": False, "code": "wait_stopped", "run_id": context.run_id, "name": args.name,
                  "summary": "the wait was ended before the lock was yours", "next": f"orchestra_cli.py lock wait {args.name}"}
    finally:
        for value in names:
            signal.signal(getattr(signal, value), previous[value])
    waited = time.time() - waiting_since
    if answer["ok"] and agent_id and waited >= 1:
        ledger.add_device_wait(context.run, agent_id, waited)
    if not answer["ok"] and answer["code"] in (*WAITABLE_CODES, "wait_stopped"):
        _tell_lead_timed_out(context, args, is_waiter_told=_tell_left_queue(context, args))
    return answer


def _tell_lead_timed_out(context: RunContext, args, is_waiter_told: bool) -> None:
    """Once per waiter and lock, only when the waiter itself stopped: a live one keeps its place and queues again (status shows it)"""
    agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
    if agent_id and not stops.is_stopped(context.run, agent_id=agent_id) and _is_waiter_stopped(context.run, agent_id, is_waiter_told):
        name = computer_locks.normalise_lock_name(args.name)
        watcher._say_once(context.run, f"lock_timeout:{name}:{agent_id}",
                          f"lock {name}: the wait of {agent_id} timed out before it got it. Its place in the queue is kept")


def _is_waiter_stopped(run, agent_id: str, is_waiter_told: bool) -> bool:
    """Ended, closed, at its limit, or idle and out of reach"""
    if lock_holders.verdict(run, agent_id)[0] == lock_holders.DEAD or app_state.closed_ids(run, [agent_id]):
        return True
    return not is_waiter_told and bool(app_state.idle_ids(run, [agent_id]))


def _tell_left_queue(context: RunContext, args) -> bool:
    """A dropped wait wakes nobody by itself: the waiting session is told to queue again; True when the message got there"""
    agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
    agent = roster.agent_by_id(context.run, agent_id) if agent_id else None
    if agent is None or stops.is_stopped(context.run, agent_id=agent_id):
        return False
    return watcher._send(agent, f"Your wait for lock {args.name} ended without it. Your place is kept, but it counts only while "
                                f"you wait: still need it, run orchestra_cli.py lock wait {args.name} as a background command.")


def _look_until_taken(context: RunContext, args) -> dict:
    deadline = time.time() + args.timeout_min * 60
    said = None
    while True:
        answer = _take(context, args, True)
        reason = None if answer["ok"] else f"{answer['code']}: {answer.get('summary', '')}"
        if reason and reason != said:
            # One log line each time the reason changes (stderr: the answer on stdout stays one JSON)
            print(f"[lock wait {args.name}] {reason}", file=sys.stderr, flush=True)
            said = reason
        if answer["ok"] or answer["code"] not in WAITABLE_CODES or time.time() >= deadline:
            return answer
        time.sleep(WAIT_POLL_SECONDS)


def cmd_run(args) -> dict:
    """Wait for the lock > run the command, renewing the lease while it lives > release (also on failure)"""
    def execute(context: RunContext) -> dict:
        if not args.run_command:
            return {"ok": False, "code": "bad_args", "summary": "no command to run",
                    "next": f"orchestra_cli.py lock run {args.name} -- <command>"}
        name = computer_locks.normalise_lock_name(args.name)
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        is_nested = name in os.environ.get(RUNNING_UNDER_VARIABLE, "").split(",")
        if not is_nested:
            refused = _claim_turn(context, args, name)
            if refused:
                return refused
        is_kept = True
        try:
            exit_status = _run_renewing(context, args, name)
        except KeyboardInterrupt:
            exit_status = 130
        finally:
            if not is_nested:
                record = computer_locks.record_of(name)
                is_kept = computer_locks.end_run(name, context.run_id, agent_id, os.getpid())
                if not is_kept and device_lock_bridge.is_device_lock_name(name):
                    _give_back_device_lease(context, name, agent_id, record)
        return {"ok": exit_status == 0, "code": "ok" if exit_status == 0 else "command_failed", "run_id": context.run_id,
                "name": name, "command_exit": exit_status, "summary": f"command exited {exit_status}; lock "
                + ("kept (held outside this command)" if is_kept else "released"), "next": None}

    return in_run(args, execute)


def _claim_turn(context: RunContext, args, name: str) -> Optional[dict]:
    """Waits for the lock and for any other `lock run` of the same agent to end; the refusal answer when it cannot"""
    deadline = time.time() + args.timeout_min * 60
    said = False
    while True:
        granted = _wait(context, args)
        if not granted["ok"]:
            return granted
        if computer_locks.claim_runner(name, granted["grant"], os.getpid()):
            return None
        if time.time() >= deadline:
            return {"ok": False, "code": "lock_running", "run_id": context.run_id, "name": name,
                    "summary": "another `lock run` of yours is still using it", "next": "run it again when that one ends"}
        if not said:
            print(f"[lock run {name}] waiting: another lock run of yours is using it", file=sys.stderr, flush=True)
            said = True
        time.sleep(WAIT_POLL_SECONDS)


def _run_renewing(context: RunContext, args, name: str) -> int:
    """The command's exit status; the lease is renewed while it runs, and a kill of this CLI stops the command first"""
    def interrupt(*_signal) -> None:
        raise KeyboardInterrupt

    names = [value for value in ("SIGTERM", "SIGHUP") if hasattr(signal, value)]
    previous = {value: signal.signal(getattr(signal, value), interrupt) for value in names}
    # Renew three times per lease, at most a minute apart
    interval = max(1.0, min(60.0, context.lease_minutes(args.minutes) * 20))
    child = group = None
    try:
        command = [shutil.which(args.run_command[0]) or args.run_command[0], *args.run_command[1:]]
        try:
            under = ",".join(value for value in (os.environ.get(RUNNING_UNDER_VARIABLE), name) if value)
            child, group = job_object.start(command, start_new_session=os.name != "nt",
                                            env={**os.environ, RUNNING_UNDER_VARIABLE: under})
        except OSError as error:
            print(f"[lock run {args.name}] cannot start: {error}", file=sys.stderr, flush=True)
            return 127
        idle_watch = idle_command.IdleWatch()
        while True:
            try:
                status = child.wait(timeout=interval)
                return status if status >= 0 else 128 - status
            except subprocess.TimeoutExpired:
                _tell_idle_command(context, name, idle_watch.idle_seconds(idle_command.tree_cpu_seconds(child.pid)))
                renewed = _take(context, args, False)
                if renewed["ok"]:
                    # Lost and taken back: the new grant carries no runner yet
                    computer_locks.claim_runner(name, renewed["grant"], os.getpid())
                else:
                    holder = (renewed.get("details") or {}).get("holder_agent")
                    problem = (f"another agent ({holder}) holds it now; this command still runs, so the two overlap" if holder
                               else f"lease not renewed: {renewed['code']}")
                    print(f"[lock run {name}] {problem}", file=sys.stderr, flush=True)
    finally:
        if child is not None and child.poll() is None:
            _stop_command(child, group)
        job_object.close(group)
        for value in names:
            signal.signal(getattr(signal, value), previous[value])


def _tell_idle_command(context: RunContext, name: str, idle_seconds: float) -> None:
    """A command that stopped using the processor while others queue for its lock: the lead is told once"""
    if idle_seconds < idle_command.IDLE_COMMAND_SECONDS:
        return
    waiters = computer_locks.queues().get(name)
    record = computer_locks.record_of(name)
    if not waiters or record is None:
        return
    watcher._say_once(context.run, f"lock_idle_command:{name}:{record['grant']}",
                      f"lock {name}: the command of {record['agent_id']} has used no processor time for {int(idle_seconds // 60)} min "
                      f"and {len(waiters)} wait for it. It may be stuck (work handed to a background daemon looks the same): "
                      "look at it, or stop that worker. The lock is not taken away.")


def _stop_command(child, group: dict | None) -> None:
    """The command and what it started: asked to end, killed after 10 seconds"""
    for is_forced in (False, True):
        try:
            if os.name == "nt":
                left = job_object.end(group["name"]) if group else None
                if left is None:
                    print("[lock run] only the command itself was ended: what it started may still run", file=sys.stderr, flush=True)
                elif left:
                    print(f"[lock run] could not end pid {', '.join(map(str, left))}", file=sys.stderr, flush=True)
                child.kill()
            else:
                os.killpg(child.pid, signal.SIGKILL if is_forced else signal.SIGTERM)
            child.wait(timeout=10)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def _is_stopped(project: str, run_id: str, agent_id: str) -> bool:
    return lock_holders.is_limit_stopped(store.run_dir(project, run_id), agent_id)


def _expected_minutes(args, name: str) -> Optional[float]:
    """As stated; a phone always has one, so a holder that keeps it too long is told to the lead"""
    stated = getattr(args, "expected_minutes", None)
    return stated or (DEVICE_EXPECTED_MINUTES if device_lock_bridge.is_device_lock_name(name) else None)


def _queue_rank(entry: dict) -> int:
    return priority.agent_rank(entry["project"], entry["run_id"], entry["agent_id"])


def _tell_overrun(name: str, record: dict) -> None:
    """A holder over the minutes it stated: the lead of its run is told once"""
    expected = record.get("expected_minutes")
    held = (time.time() - record.get("held_from", time.time())) / 60
    if expected and held > expected and computer_locks.claim_notice(name, record["grant"], "overrun"):
        watcher._say_once(store.run_dir(record["project"], record["run_id"]), f"lock_overrun:{name}:{record['grant']}",
                          f"lock {name}: {record['agent_id']} said {expected:g} min and holds it for {int(held)} min while "
                          f"others wait. To pass it on now: orchestra_cli.py lock take-over {name} --agent-id <who>")


def _dead_grant(context: RunContext, name: str, agent_id: str) -> Optional[int]:
    """The grant of a holder that can never give the lock back; a holder that cannot be judged is told to the lead once"""
    record = computer_locks.record_of(name)
    if record is None or (record["run_id"], record["agent_id"]) == (context.run_id, agent_id):
        return None
    run = store.run_dir(record["project"], record["run_id"])
    if record.get("is_holder_ended"):
        return None if _is_holder_busy(record) else record["grant"]
    if not (has_passed(record["lease_until"]) or lock_holders.is_limit_stopped(run, record["agent_id"])):
        return None
    state, why = lock_holders.verdict(run, record["agent_id"])
    if state == lock_holders.DEAD and not lock_holders.has_running_build(record["agent_id"]):
        return record["grant"]
    if state == lock_holders.UNKNOWN:
        watcher._say_once(context.run, f"lock_unknown:{name}:{record['grant']}",
                          f"lock {name} is past its lease and its holder {record['agent_id']} cannot be judged ({why}). "
                          f"Look at it, then: orchestra_cli.py lock take {name} --holder-observed gone|idle")
    return None


def _note_ended_holder(name: str, taker_id: str) -> None:
    """Lease or not: what the app says about the holder is put on the record (archived at once, closed after two looks)"""
    record = computer_locks.record_of(name)
    if record is None or record["agent_id"] == taker_id or not computer_locks.claim_ended_look(name):
        return
    run = store.run_dir(record["project"], record["run_id"])
    agent_ids = [record["agent_id"]]
    state = ("ended" if app_state.ended_ids(run, agent_ids)
             else "closed" if app_state.closed_ids(run, agent_ids) else None)
    computer_locks.note_holder_state(name, record["grant"], state)


def _is_holder_busy(record: dict) -> bool:
    """A command of the holder still runs: its `lock run`, a build, or one driving the device"""
    runner = record.get("runner")
    return bool(runner and proc.pid_alive(runner)) or lock_holders.has_running_build(record["agent_id"]) \
        or lock_holders.is_driving_device(record["agent_id"])


def _look_at_holder(name: str, taker_id: str) -> None:
    """Another agent asks for a held lock > a build lock: idle builds are pointed out; any other: use renews it, expiry asks
    Only the holder's session is ever written to
    """
    held = computer_locks.record_of(name)
    # A closed holder is never written to: a message would bring its session back
    if held is None or held["agent_id"] == taker_id or held.get("is_holder_ended") or held.get("closed_since"):
        return
    _tell_overrun(name, held)
    record = computer_locks.claim_idle_look(name)
    if record is None:
        return
    if "build" in name and not name.startswith(model_seats.SEAT_PREFIX):
        _tell_idle_builder(name, record)
    elif lock_holders.is_driving_device(record["agent_id"]):
        computer_locks.renew_in_use(name, record["grant"])
    elif has_passed(record["lease_until"]) and computer_locks.claim_notice(name, record["grant"], record["lease_until"]):
        # Whether it is still used cannot be told: ask, never assume
        _tell_holder(record, f"lock {name}: your lease ended and others are waiting. Still using it: orchestra_cli.py lock take "
                             f"{name} (renews). Done: orchestra_cli.py lock release {name}.")


def _tell_idle_builder(name: str, record: dict) -> None:
    """No build of the holder for 10 minutes > told once; the lock stays"""
    # Windows cannot list the holder's commands, so idle cannot be told there
    if os.name == "nt":
        return
    seconds = computer_locks.note_idle(name, record["grant"], lock_holders.has_running_build(record["agent_id"]))
    if seconds < computer_locks.IDLE_HOLDER_SECONDS or not computer_locks.claim_notice(name, record["grant"], "idle"):
        return
    _tell_holder(record, f"lock {name}: others are waiting and no build of yours has run for {int(seconds // 60)} minutes. "
                         f"Start the work now, or: orchestra_cli.py lock release {name}. The lock is not taken away.")


def _tell_holder(record: dict, text: str) -> None:
    holder = roster.agent_by_id(store.run_dir(record["project"], record["run_id"]), record["agent_id"])
    if holder is not None:
        watcher._send(holder, text)


def _take(context: RunContext, args, is_waiting: bool) -> dict:
    minutes = context.lease_minutes(args.minutes)
    if not is_valid_lease_minutes(minutes):
        return refusal_answer(context, bad_lease_refusal(minutes))
    agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
    if not agent_id:
        return refusal_answer(context, Refusal("lock_needs_agent", {}))
    if lock_holders.is_limit_stopped(context.run, agent_id):
        return refusal_answer(context, Refusal("lock_taker_stopped", {"agent_id": agent_id}))
    agent = roster.agent_by_id(context.run, agent_id)
    run_meta = store.read_json(context.run / store.RUN_FILE_NAME, {})
    name = computer_locks.normalise_lock_name(args.name)
    is_model_seat = name.startswith(model_seats.SEAT_PREFIX)
    slots = (max(1, int(context.effective.get("machine.heavy_slots") or 1)) if name == computer_locks.HEAVY_NAME
             else model_seats.slots_for(context.effective, name) if is_model_seat else 1)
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
    # Before the take: a lock seen in use is renewed before it could be judged stale
    look_alike = computer_locks.similar_name(name)
    held_names = computer_locks.family(name) or [name]
    for held_name in held_names:
        _note_ended_holder(held_name, agent_id)
        _look_at_holder(held_name, agent_id)
    try:
        with device_lock_bridge.exclusive(_bridge_lock_path()):
            # A device that a pro-launch lease of another session holds is not taken (the same device, the same answer)
            leased = device_lock_bridge.blocking_launch_lease(_launch_ledger_path(), name, own_ids, proc.pid_alive)
            if leased:
                left = computer_locks.queue_up(name, holder, getattr(args, "wait_started", None)) if is_waiting else None
                if left:
                    return refusal_answer(context, left)
                return refusal_answer(context, Refusal("device_leased", leased))
            # The caller already drives the device by its own lease: whoever queues for it cannot use it yet anyway
            is_leased_by_caller = device_lock_bridge.blocking_launch_lease(_launch_ledger_path(), name, (), proc.pid_alive)
            dead_grant = next((grant for grant in (_dead_grant(context, held_name, agent_id) for held_name in held_names)
                               if grant is not None), None)
            granted = computer_locks.take(name, holder, minutes, args.holder_observed, dead_grant,
                                          (lambda *_waiter: True) if is_leased_by_caller else _is_stopped, is_waiting,
                                          args.lock_command != "run", _queue_rank, _expected_minutes(args, name), slots,
                                          getattr(args, "wait_started", None))
    except device_lock_bridge.BridgeLockBusy as error:
        return refusal_answer(context, Refusal("device_check_busy", {"name": name, "reason": str(error)[:200]}))
    if isinstance(granted, Refusal):
        return _taken_answer(context, granted)
    next_text = f"use it, take it again to keep it longer, then: orchestra_cli.py lock release {name}"
    if not own_ids:
        # No id variable in this shell: pro-launch can only tell this session from others by an id it is given
        next_text += f"; export LAUNCH_SESSION={agent_id} first, or pro-launch treats you as another session and refuses the device"
    warnings = ([f"{name} is a new name and {look_alike} is in use: if you meant that one, release {name} and use it"]
                if look_alike else [])
    return {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "grant": granted["grant"],
            **({"warnings": warnings} if warnings else {}),
            "lease_until": granted["lease_until"],
            "summary": context.texts.text("lock.taken", name=name, until=granted["lease_until"]), "next": next_text}



def _launch_ledger_path():
    """pro-launch device lease record: work/launch/_machine/device-claims.json"""
    return work_dir("launch").joinpath(*device_lock_bridge.LAUNCH_LEDGER_PARTS)


def _bridge_lock_path():
    """Machine-wide lock shared with pro-launch: work/launch/_machine/device-bridge.lock"""
    return work_dir("launch").joinpath(*device_lock_bridge.BRIDGE_LOCK_PARTS)


def _taken_answer(context: RunContext, refusal: Refusal) -> dict:
    answer = refusal_answer(context, refusal)
    if refusal.code in ("lock_held", "lock_queued"):
        answer["next"] = (f"orchestra_cli.py lock wait {refusal.details['name']} as a background command; it returns when "
                          "the lock is yours")
    elif refusal.code == "lock_stale":
        details = refusal.details
        runtime = runtimes.get(details["holder_runtime"]) if details["holder_runtime"] in runtimes.names() else None
        if runtime:
            answer["status_call"] = runtime.status_call(details["holder_agent"])
        answer["next"] = (("make status_call" if runtime else "look at the holder by hand")
                          + f"; only when it is gone or idle: lock take {details['name']} --holder-observed gone|idle")
    return answer


def release_stopped(run: Path, run_id: str, agent_id: str) -> list:
    """A worker stopped at its limit gives its locks back, except while its build still runs"""
    names = computer_locks.held_by(run_id, agent_id)
    if not names or lock_holders.has_running_build(agent_id):
        return []
    return [name for name in names if not isinstance(computer_locks.release(name, run_id, agent_id, False), Refusal)]


def cmd_release(args) -> dict:
    def execute(context: RunContext) -> dict:
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        is_lead = seat.is_holder(context.run, {value for value in (agent_id, caller_identity.environment_session_id()) if value})
        name = computer_locks.normalise_lock_name(args.name)
        record = computer_locks.record_of(name)
        released = computer_locks.release(name, context.run_id, agent_id, is_lead)
        if isinstance(released, Refusal):
            return refusal_answer(context, released)
        waiting = released.get("waiting", [])
        summary = context.texts.text("lock.released" if released else "lock.was_free", name=name)
        answer = {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "waiting": waiting, "summary": summary,
                  "next": None}
        if device_lock_bridge.is_device_lock_name(name):
            answer.update(_give_back_device_lease(context, name, agent_id, record))
        return answer

    return in_run(args, execute)


def cmd_leave(args) -> dict:
    """The waiting agent, or the lead of its run, takes it out of the line; the holder of the lock is not touched"""
    def execute(context: RunContext) -> dict:
        own_id = caller_identity.known_agent_id(context.run)
        agent_id = args.agent_id or own_id
        if not agent_id:
            return refusal_answer(context, Refusal("lock_needs_agent", {}))
        name = computer_locks.normalise_lock_name(args.name)
        caller_ids = {own_id, *caller_identity.environment_ids()} - {None, ""}
        if agent_id not in caller_ids and not seat.is_holder(context.run, caller_ids):
            return refusal_answer(context, Refusal("lock_leave_denied", {"name": name, "agent_id": agent_id}))
        left = computer_locks.leave(name, context.run_id, agent_id, _is_stopped, _queue_rank)
        answer = {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "agent_id": agent_id, "next": None,
                  "was_queued": left["was_queued"],
                  "summary": context.texts.text("lock.left" if left["was_queued"] else "lock.not_queued",
                                                name=name, agent_id=agent_id)}
        waiter = left["next_waiter"]
        if waiter:
            answer["next_agent"] = waiter["agent_id"]
            answer["is_next_told"] = _tell_first_in_line(name, waiter, agent_id)
        return answer

    return in_run(args, execute)


def _tell_first_in_line(name: str, waiter: dict, leaver: str) -> bool:
    """False when no message can reach that session; its running `lock wait` still gets the lock in turn"""
    agent = roster.agent_by_id(store.run_dir(waiter["project"], waiter["run_id"]), waiter["agent_id"])
    return agent is not None and watcher._send(
        agent, f"lock {name}: {leaver} left the queue and you are first in line. Keep `orchestra_cli.py lock wait {name}` "
               f"running; it returns when the lock is yours.")


def _give_back_device_lease(context: RunContext, name: str, agent_id: Optional[str], record: Optional[dict]) -> dict:
    """The holder's own pro-launch lease on that device goes back with the lock, unless a command of its still runs"""
    holder = (record or {}).get("agent_id") or agent_id
    if not holder:
        return {}
    agent = roster.agent_by_id(context.run, holder)
    ids = {holder, *((record or {}).get("session_ids") or []), *([agent.session_id] if agent and agent.session_id else [])}
    if holder in caller_identity.environment_ids():
        ids.update(caller_identity.environment_ids())
    if lock_holders.has_running_build(holder):
        return {"lease_note": "pro-launch lease kept: a command of the holder still runs"}
    try:
        with device_lock_bridge.exclusive(_bridge_lock_path()):
            outcome = device_lock_bridge.drop_launch_leases(_launch_ledger_path(), name, ids)
    except (device_lock_bridge.BridgeLockBusy, OSError) as error:
        return {"lease_note": f"pro-launch lease not checked: {str(error)[:200]}"}
    answer = {}
    if outcome["released"]:
        answer["released_leases"] = outcome["released"]
    if outcome["kept"]:
        answer["lease_note"] = (f"pro-launch lease on {', '.join(outcome['kept'])} kept: it changed device settings; "
                                "release it with pro-launch app release")
    return answer


def _holder_facts(row: dict) -> dict:
    """Minutes since the holder last showed life (take, renewal, heartbeat), and whether the app closed it"""
    run = store.run_dir(row["project"], row["run_id"])
    is_closed = bool(app_state.closed_ids(run, [row["agent_id"]]))
    is_idle = not is_closed and bool(app_state.idle_ids(run, [row["agent_id"]]))
    seen = [row.get("seen_at") or 0]
    seen += [moment.timestamp() for moment in (leases.parse_timestamp(task.get("last_seen")) for task in ledger.list_tasks(run)
                                               if task.get("agent_id") == row["agent_id"]) if moment]
    return {"silent_minutes": int((time.time() - max(seen)) // 60) if max(seen) else None,
            "is_holder_ended": bool(app_state.ended_ids(run, [row["agent_id"]])), "is_holder_closed": is_closed, "is_holder_idle": is_idle}


def _unused_text(texts, row: dict, queues: dict) -> str:
    """A phone others queue for that its holder has not been seen using for a while"""
    if not (device_lock_bridge.is_device_lock_name(row["name"]) and queues.get(row["name"]) and row.get("used_at")):
        return ""
    minutes = int((time.time() - row["used_at"]) // 60)
    return f" · {texts.text('lock.unused', minutes=minutes)}" if minutes >= UNUSED_SHOWN_MINUTES else ""


def cmd_list(args) -> dict:
    texts = strings.Strings(strings.language(args.lang))
    queues = computer_locks.queues(_queue_rank)
    rows = [{**row, **_holder_facts(row)} for row in computer_locks.held()]
    lines = [texts.text("lock.row", name=row["name"], run=row["run_name"] or row["run_id"], agent=row["agent_id"],
                        until=row["lease_until"]) + (f" ({texts.text('lock.stale_mark')})" if row["is_stale"] else "")
             + ("" if row["silent_minutes"] is None else f" · {texts.text('lock.silent', minutes=row['silent_minutes'])}")
             + (f" · {texts.text('lock.holder_ended')}" if row["is_holder_ended"] else "")
             + (f" · {texts.text('lock.holder_closed')}" if row["is_holder_closed"] else "")
             + (f" · {texts.text('lock.holder_idle')}" if row["is_holder_idle"] else "")
             + _unused_text(texts, row, queues)
             for row in rows]
    leased = [lease for lease in device_lock_bridge.live_launch_leases(_launch_ledger_path(), proc.pid_alive)
              if not any(device_lock_bridge.lock_names_device(row["name"], key) for row in rows
                         for key in (lease["device"], lease["instance"]))]
    lines += [texts.text("lock.leased_row", device=lease["instance"], session=lease["session"], used=lease["last_used"])
              for lease in leased]
    return {"ok": True, "code": "ok", "locks": rows, "queues": queues, "leased_without_lock": leased,
            "summary": "\n".join(lines) or texts.text("lock.none"), "next": None}


def cmd_take_over(args) -> dict:
    """Lead only: the named agent has the lock at once; the one that held it is told to stop using it"""
    def execute(context: RunContext) -> dict:
        name = computer_locks.normalise_lock_name(args.name)
        minutes = context.lease_minutes(args.minutes)
        if not is_valid_lease_minutes(minutes):
            return refusal_answer(context, bad_lease_refusal(minutes))
        agent = roster.agent_by_id(context.run, args.agent_id)
        run_meta = store.read_json(context.run / store.RUN_FILE_NAME, {})
        holder = computer_locks.Holder(context.run_id, context.project_info.key, run_meta.get("name"), args.agent_id,
                                       agent.runtime if agent else None)
        outcome = computer_locks.hand_over(name, holder, minutes)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        previous, holder = outcome
        lost_by = previous.get("agent_id") if previous.get("agent_id") != args.agent_id else None
        if lost_by and not previous.get("closed_since"):
            _tell_holder(previous, f"lock {name}: the lead passed it to {args.agent_id}. Stop using it now; "
                                   f"queue again if you still need it: orchestra_cli.py lock wait {name}")
        _tell_holder({"project": holder.project, "run_id": holder.run_id, "agent_id": args.agent_id},
                     f"lock {name} is yours now (the lead passed it to you)")
        return {"ok": True, "code": "ok", "run_id": context.run_id, "name": name, "from_agent": lost_by,
                "summary": f"{name} is now held by {args.agent_id}" + (f"; {lost_by} was told to stop" if lost_by else ""),
                "next": None}

    return in_run(args, execute)


def cmd_yield(args) -> dict:
    """The holder lets the next in line go between two runs and keeps a place behind those already waiting"""
    def execute(context: RunContext) -> dict:
        name = computer_locks.normalise_lock_name(args.name)
        agent_id = args.agent_id or caller_identity.known_agent_id(context.run)
        if not agent_id:
            return refusal_answer(context, Refusal("lock_needs_agent", {}))
        outcome = computer_locks.give_turn(name, context.run_id, agent_id)
        if isinstance(outcome, Refusal):
            return refusal_answer(context, outcome)
        answer = {"ok": True, "code": "ok", "run_id": context.run_id, "name": name,
                  "summary": f"you let {name} go and keep a place in the queue",
                  "next": f"orchestra_cli.py lock wait {name} as a background command, before your next run"}
        if device_lock_bridge.is_device_lock_name(name):
            answer.update(_give_back_device_lease(context, name, agent_id, outcome))
        return answer

    return in_run(args, execute)


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add lock take/release/list to the CLI parser (common holds --lang and --brief)"""
    lock = commands_parser.add_parser("lock", help="things that exist once on this computer (real phone or simulator as device:<serial>, browser session, release)")
    lock_commands = lock.add_subparsers(dest="lock_command", required=True)
    run_option = run_option_parser()
    take = lock_commands.add_parser("take", parents=[common, run_option], help="hold it for some minutes, or see who does")
    take.add_argument("--minutes", type=float, help="how long (default: the lease_minutes setting)")
    take.add_argument("--holder-observed", choices=computer_locks.HOLDER_STATES,
                      help="for a stale lock only: what the holder's status call showed")
    take.add_argument("--expected-minutes", type=float, help="how long you need it; the lead is told when you run over")
    take.set_defaults(handler=cmd_take)
    take_over = lock_commands.add_parser("take-over", parents=[common, run_option],
                                         help="lead only: pass a held lock to an agent at once")
    take_over.add_argument("name")
    take_over.add_argument("--agent-id", required=True, help="who gets it")
    take_over.add_argument("--minutes", type=float, help="how long (default: the lease_minutes setting)")
    take_over.set_defaults(handler=cmd_take_over, lead_only=seat.always)
    wait = lock_commands.add_parser("wait", parents=[common, run_option],
                                    help="queue for it and return once it is yours (run as a background command)")
    wait.add_argument("--minutes", type=float, help="how long to hold it once granted (default: the lease_minutes setting)")
    wait.add_argument("--timeout-min", type=float, default=WAIT_DEFAULT_MINUTES, help="give up after this long")
    wait.add_argument("--expected-minutes", type=float, help="how long you need it; the lead is told when you run over")
    wait.set_defaults(handler=cmd_wait, holder_observed=None)
    run_under = lock_commands.add_parser("run", parents=[common, run_option],
                                         help="NAME -- COMMAND: wait, run it, renew meanwhile, release; exits with its status")
    run_under.add_argument("name")
    run_under.add_argument("--agent-id", help="who holds it (default: this session's agent)")
    run_under.add_argument("--minutes", type=float, help="lease length, renewed while the command runs")
    run_under.add_argument("--expected-minutes", type=float, help="how long you need it; the lead is told when you run over")
    run_under.add_argument("--timeout-min", type=float, default=WAIT_DEFAULT_MINUTES, help="give up waiting after this long")
    run_under.set_defaults(handler=cmd_run, holder_observed=None)
    release = lock_commands.add_parser("release", parents=[common, run_option], help="give it back")
    release.set_defaults(handler=cmd_release)
    give_turn = lock_commands.add_parser("yield", parents=[common, run_option],
                                         help="between two runs: the next in line goes, you keep a place")
    give_turn.set_defaults(handler=cmd_yield)
    leave = lock_commands.add_parser("leave", parents=[common, run_option],
                                     help="stop waiting: the waiting agent, or the lead of its run")
    leave.set_defaults(handler=cmd_leave)
    for command in (take, wait, release, give_turn, leave):
        command.add_argument("name", help="what is locked (lowercased), e.g. device:<serial>, browser, release:<repo>")
        command.add_argument("--agent-id", help=f"your agent id (default: {caller_identity.agent_id_env_text()})")
    listing = lock_commands.add_parser("list", parents=[common], help="every lock held on this computer")
    # Taken like take/release so a lead can pass the same flags; a lock belongs to the computer, so every run's locks are listed
    listing.add_argument("--run", help="accepted like take and release; every lock on this computer is listed whatever the run")
    listing.set_defaults(handler=cmd_list)
