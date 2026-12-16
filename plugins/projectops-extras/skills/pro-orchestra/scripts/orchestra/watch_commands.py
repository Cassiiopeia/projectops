"""`watch` — the run's usage-limit watcher: start it, show it, switch it off"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import run_context, store, watcher


def cmd_watch(args) -> dict:
    if args.loop:
        watcher.loop(Path(args.loop))
        return {"ok": True, "summary": "watcher ended"}
    return run_context.in_run(args, lambda context: _watch(context, args))


def _watch(context: run_context.RunContext, args) -> dict:
    path = watcher.state_path(context.run)
    if args.off or args.on:
        with store.locked(path):
            # A running watcher ends at its next look
            store.write_json(path, {**store.read_json(path, {}), "is_off": bool(args.off)}, 0o600)
    if args.once:
        return {"ok": True, "summary": "looked once", "done": watcher.tick(context.run)}
    if not args.off:
        watcher.ensure_started(context.run, context.effective)
    state = store.read_json(path, {})
    is_running = watcher.is_alive(state) and not state.get("is_off")
    return {"ok": True, "summary": f"the watcher of this run is {'running' if is_running else 'off'}",
            "is_running": is_running, "waiting": state.get("waiting") or [], "last_error": state.get("last_error"),
            "next": "orchestra_cli.py watch --off" if is_running else "orchestra_cli.py watch --on"}


def register(commands, common: argparse.ArgumentParser) -> None:
    watch = commands.add_parser("watch", parents=[common, run_context.run_option_parser()],
                                help="the usage-limit watcher of the run: state, --off, --on")
    switch = watch.add_mutually_exclusive_group()
    switch.add_argument("--off", action="store_true", help="stop watching this run")
    switch.add_argument("--on", action="store_true", help="watch this run again")
    watch.add_argument("--once", action="store_true", help="look once now and act")
    watch.add_argument("--loop", metavar="RUN_DIR", help=argparse.SUPPRESS)
    watch.set_defaults(handler=cmd_watch)
