"""`watch` — the usage-limit watcher for this run: show it, switch it on or off"""
from __future__ import annotations

import argparse

from . import run_context, store, watcher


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
        setting = {"below_percent": below} if args.auto_next == "on" else None
        with store.locked(path):
            store.write_json(path, {**store.read_json(path, {}), "auto_next": setting}, 0o600)
    if args.once:
        return {"ok": True, "summary": "looked once", "done": watcher.tick(context.run)}
    watcher.ensure_started(context.run, context.effective)
    state = store.read_json(path, {})
    is_running = watcher.is_watched(context.run, context.effective) and watcher.is_alive(
        store.read_json(watcher.process_path(), {}))
    return {"ok": True, "summary": f"this run is {'watched' if is_running else 'not watched'}", "is_running": is_running,
            "waiting": state.get("waiting") or [], "auto_next": state.get("auto_next"), "last_error": state.get("last_error"),
            "next": "orchestra_cli.py watch --off" if is_running else "orchestra_cli.py watch --on"}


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
    watch.add_argument("--once", action="store_true", help="look once now and act")
    watch.add_argument("--loop", action="store_true", help=argparse.SUPPRESS)
    # Handing out work spends usage: the switch is the lead's
    watch.set_defaults(handler=cmd_watch, lead_only=lambda args, _run: bool(args.auto_next))
