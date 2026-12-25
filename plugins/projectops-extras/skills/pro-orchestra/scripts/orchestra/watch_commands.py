"""`watch` — the usage-limit watcher for this run: show it, switch it on or off"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from . import run_context, store, watcher
from .leases import has_passed, parse_timestamp


def cmd_watch(args) -> dict:
    if args.loop:
        watcher.loop()
        return {"ok": True, "summary": "watcher ended"}
    return run_context.in_run(args, lambda context: _watch(context, args))


def _watch(context: run_context.RunContext, args) -> dict:
    path = watcher.state_path(context.run)
    if args.off or args.on:
        with store.locked(path):
            # A running watcher sees it at its next look
            store.write_json(path, {**store.read_json(path, {}), "is_off": bool(args.off), "is_on": bool(args.on)}, 0o600)
    if args.auto_next:
        below = args.auto_next_below
        with store.locked(path):
            saved = store.read_json(path, {})
            resting = (saved.get("auto_next") or {}).get("resting") or []
            setting = {"below_percent": below, "resting": resting} if args.auto_next == "on" else None
            store.write_json(path, {**saved, "auto_next": setting}, 0o600)
    if args.until and not args.rest:
        return {"ok": False, "code": "bad_args", "summary": "--until goes with --rest AGENT",
                "next": "orchestra_cli.py watch --rest <agent> --until HH:MM"}
    if args.rest or args.wake:
        refused = _rest(path, args)
        if refused:
            return refused
    if args.once:
        return {"ok": True, "summary": "looked once", "done": watcher.tick(context.run)}
    watcher.ensure_started(context.run, context.effective)
    state = store.read_json(path, {})
    is_running = watcher.is_watched(context.run, context.effective) and watcher.is_alive(
        store.read_json(watcher.process_path(), {}))
    resting_until = {agent_id: until for agent_id, until in (state.get("rest_until") or {}).items() if not has_passed(until)}
    listed = "".join(f"; {agent_id} rests until {parse_timestamp(until).astimezone():%H:%M}" for agent_id, until in resting_until.items())
    return {"ok": True, "summary": f"this run is {'watched' if is_running else 'not watched'}{listed}", "is_running": is_running,
            "rest_until": resting_until,
            "waiting": state.get("waiting") or [], "auto_next": state.get("auto_next"), "last_error": state.get("last_error"),
            "next": "orchestra_cli.py watch --off" if is_running else "orchestra_cli.py watch --on"}


def _rest(path, args) -> dict | None:
    """--rest / --wake: a worker told to stand down is given nothing by auto next
    With --until the watcher also says nothing about its closed, ended or silent session before that time
    """
    until = None
    if args.until:
        until = _next_time_text(args.until)
        if until is None:
            return {"ok": False, "code": "bad_args", "summary": f"--until is not a time: {args.until}",
                    "next": "orchestra_cli.py watch --rest <agent> --until 14:20"}
    with store.locked(path):
        saved = store.read_json(path, {})
        setting = saved.get("auto_next")
        rest_until = dict(saved.get("rest_until") or {})
        agent_id = args.rest or args.wake
        # Without --until, resting only means something to auto next
        if not setting and not until and agent_id not in rest_until:
            return {"ok": False, "code": "auto_next_off", "summary": "auto next is off for this run",
                    "next": "orchestra_cli.py watch --auto-next on, or watch --rest <agent> --until HH:MM"}
        rest_until.pop(agent_id, None)
        if until:
            rest_until[agent_id] = until
        if setting:
            resting = [other for other in setting.get("resting") or [] if other != agent_id]
            setting["resting"] = [*resting, args.rest] if args.rest else resting
        store.write_json(path, {**saved, "auto_next": setting, "rest_until": rest_until}, 0o600)
    return None


def _next_time_text(clock_text: str) -> str | None:
    """HH:MM of this computer > the next such moment as ISO 8601 with its zone; None when it is not a time"""
    try:
        clock = datetime.strptime(clock_text, "%H:%M")
    except ValueError:
        return None
    now = datetime.now().astimezone()
    moment = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
    return (moment if moment > now else moment + timedelta(days=1)).isoformat()


def register(commands, common: argparse.ArgumentParser) -> None:
    watch = commands.add_parser("watch", parents=[common, run_context.run_option_parser()],
                                help="the usage-limit watcher of the run: state, --off, --on")
    switch = watch.add_mutually_exclusive_group()
    switch.add_argument("--off", action="store_true", help="stop watching this run")
    switch.add_argument("--on", action="store_true", help="watch this run again")
    watch.add_argument("--auto-next", choices=("on", "off"),
                       help="this run only: an idle worker takes the next ready task (not held, its locks free)")
    watch.add_argument("--auto-next-below", type=float, metavar="PERCENT",
                       help="with --auto-next on: give work only while every account window is below this")
    watch.add_argument("--rest", metavar="AGENT", help="auto next gives this worker nothing until --wake")
    watch.add_argument("--until", metavar="HH:MM",
                       help="with --rest: no closed, ended or stalled alert about this worker before that time")
    watch.add_argument("--wake", metavar="AGENT", help="let auto next use this worker again")
    watch.add_argument("--once", action="store_true", help="look once now and act")
    watch.add_argument("--loop", action="store_true", help=argparse.SUPPRESS)
    # Handing out work spends usage: the switch is the lead's
    watch.set_defaults(handler=cmd_watch, lead_only=lambda args, _run: bool(args.auto_next or args.rest or args.wake))
