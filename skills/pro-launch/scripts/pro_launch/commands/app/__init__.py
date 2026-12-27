"""`app` — capture, launch, stop, type into, tap and swipe app screens; set location, permissions, push and deep links.

Each action is one module in `actions/`. Everything that differs per platform (Android, iOS) lives in the
backends of `scripts/app_input.py` — a new platform adds a backend there and leaves this folder alone.
"""
from __future__ import annotations

import os
import time

from harness_store import APP_AREA

from pro_launch.commands.app import actions as _actions
from pro_launch.commands.app import iphone
from pro_launch.registry import Command, discover_actions
from pro_launch.runtime.arg_diagnosis import merged_option
from pro_launch.runtime.context import MEMORY_CTX, project_root
from pro_launch.runtime.device_gate import gate_device_use
from pro_launch.runtime.devices import pick_device
from pro_launch.runtime.foreground import is_android_screen_off
from pro_launch.runtime.iphone import devicectl, guards
from pro_launch.runtime.output import out, set_target
from pro_launch.runtime.shots import add_shot_args

ACTIONS = discover_actions(_actions)
# Actions that read the shared positional word; any other action rejects a stray word
POSITIONAL_WORD_ACTIONS = ("session", "record", "swipe")
# Actions that need a lit screen to read or touch it
SCREEN_ACTIONS = ("shot", "tree", "tap", "swipe", "back", "type", "wait")
# (action, word) pairs that only read saved state: no ownership refusal on a device another session holds
READ_ONLY_WORDS = (("record", "status"),)


def configure(p) -> None:
    # Options shared by several actions. Options used by one action live in that action's configure
    p.add_argument("action", choices=sorted(ACTIONS))
    # Shared positional word, checked by the action that reads it
    p.add_argument("positional_word", nargs="?", default=None, metavar="WORD",
                   help="session: start · stop · status / record: start · stop · status / swipe: up · down · left · right")
    p.add_argument("--shot", default=None, help="tap·swipe·back·run: take a shot right after (name or path) — saves a separate shot call")
    p.add_argument("--root", default=".")
    p.add_argument("--device", default=None,
                   help="Android serial or iOS UDID. Default: $DEV → the only attached device")
    p.add_argument("--yes", action="store_true",
                   help="proceed even on a device held by another session (only after asking the user)")
    p.add_argument("--pkg", "--package", default=None, help="launch·terminate·relaunch·permission·push: package name / bundle ID (default: $PKG → device bind package)")
    p.add_argument("--any-app", dest="any_app", action="store_true",
                   help="tap·swipe·back·type·run·flow: send input even when the target app is not in front (system dialogs, other apps)")
    add_shot_args(p)
    for action in ACTIONS.values():
        if action.configure:
            action.configure(p)


def cmd_app(args) -> int:
    MEMORY_CTX["root"] = project_root(args)
    # Attach the harness (guide) for this app to the response — here only an explicit --pkg or $PKG.
    # A device bind package is passed only by actions that actually use it (resolve_target) (projectops#1024)
    set_target(app=getattr(args, "pkg", None) or os.environ.get("PKG"), root=MEMORY_CTX["root"], area=APP_AREA)
    # Reference point for the elapsed_seconds an action adds to its result (includes device pick and tool runs)
    args.started_monotonic = time.monotonic()
    action = ACTIONS.get(args.action, ACTIONS["launch"])
    word = getattr(args, "positional_word", None)
    if word and args.action not in POSITIONAL_WORD_ACTIONS:
        return out({"ok": False, "code": "bad_args", "error": f"app {args.action} takes no positional word: {word}",
                    "summary": f"Argument error: unexpected '{word}'",
                    "next": merged_option([word]) or f"launch_cli.py app {args.action} --help  # pass values with their option name"})
    # A physical iPhone has its own rules (borrow only, own builds only) and no --yes bypass
    target = args.device or os.environ.get("DEV")
    if devicectl.is_iphone(target):
        if action.name not in iphone.SUPPORTED_ACTIONS:
            return iphone.unsupported(target, action.name)
        if (refusal := guards.require_borrow(target)) is not None:
            return out(refusal)
        return iphone.run(action.name, args, target)
    # Ownership check and recording happen here only (declared per action via device_use)
    device_use = "read" if (args.action, word) in READ_ONLY_WORDS else action.device_use
    refusal = gate_device_use(device_use, args.device, str(MEMORY_CTX["root"]), bool(getattr(args, "yes", False)))
    if refusal is not None:
        return refusal
    if args.action in SCREEN_ACTIONS and (failure := screen_off_failure(args)) is not None:
        return failure
    return action.run(args)


def screen_off_failure(args) -> int | None:
    """An Android screen that is off answers with a black capture and a lock-screen tree: say so instead"""
    platform, dev_id, _ = pick_device(args.device)
    if platform != "android" or not is_android_screen_off(dev_id):
        return None
    return out({"ok": False, "code": "screen_off", "action": args.action, "device": dev_id,
                "error": "The screen is off", "summary": "The screen is off",
                "next": f"launch_cli.py app wake --device {dev_id}  # then run this command again"})


COMMANDS = [Command(name="app",
                    help="Capture (shot), start/stop (launch·terminate·relaunch), type, tap, swipe and go back in an app. Several steps at once (run). "
                         "Location, permissions, push, deep links (location·permission·push·openurl)",
                    run=cmd_app, configure=configure)]
