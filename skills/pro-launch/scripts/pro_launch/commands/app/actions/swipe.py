"""`app swipe` — swipe the screen."""
from __future__ import annotations


import app_input

from pro_launch.commands.app.gestures import backend_for, before_shot, gesture_result
from pro_launch.registry import Action
from pro_launch.runtime import front_guard
from pro_launch.runtime.output import out

# On Android a swipe that does not move is a long press (adb input swipe); iOS goes through Maestro, which has longPressOn
LONG_PRESS_HINT = ("Android long press: the same point twice with --ms, e.g. --from 0.6,0.55 --to 0.6,0.55 --ms 900;"
                   " iOS: longPressOn in an app flow file")


def _app_swipe(args) -> int:
    """Swipe. --dir up|down|left|right or --from/--to ratio coordinates."""
    direction = _requested_direction(args)
    if direction:
        start, end = app_input.SWIPE_DIRS[direction]
    else:
        raw_start, raw_end = getattr(args, "frm", None), getattr(args, "to", None)
        start, end = app_input.parse_ratio(raw_start), app_input.parse_ratio(raw_end)
        not_ratio = [f"--{flag} {raw}" for flag, raw, point in (("from", raw_start, start), ("to", raw_end, end))
                     if raw and not point]
        if not_ratio:
            return out({"ok": False, "code": "bad_ratio",
                        "error": f"{' and '.join(not_ratio)}: --from/--to are 0–1 ratios (e.g. 0.5,0.8). Pixels are not accepted"
                                 " — captures are scaled down, so they miss",
                        "next": f"app swipe --from 0.5,0.8 --to 0.5,0.2  # {LONG_PRESS_HINT}"})
        if not (start and end):
            return out({"ok": False, "code": "swipe_target_required",
                        "error": "Needs --dir or both --from and --to (0–1 ratio, e.g. 0.5,0.8)",
                        "next": f"app swipe --dir up  # up · down · left · right, or --from 0.5,0.8 --to 0.5,0.2; {LONG_PRESS_HINT}"})
    be, dev_id, err = backend_for(args)
    if err is not None:
        return err
    if (refused := front_guard.refuse(args, be.name, dev_id)) is not None:
        return refused
    before = before_shot(args, be, dev_id)
    ms = getattr(args, "ms", 300) or 300
    ok, detail = be.swipe_ratio(dev_id, start, end, ms)
    return gesture_result(args, be, dev_id, before, ok, detail, "swipe_failed",
                           f"Swipe {direction or f'{start}→{end}'}")


def _requested_direction(args) -> str | None:
    """--dir (or --direction), else a bare direction word (`app swipe up`)"""
    if getattr(args, "dir", None):
        return args.dir
    word = getattr(args, "positional_word", None)
    return word if word in app_input.SWIPE_DIRS else None


def configure(p) -> None:
    p.add_argument("--dir", "--direction", dest="dir", choices=sorted(app_input.SWIPE_DIRS), default=None, help="swipe: direction")
    p.add_argument("--from", dest="frm", default=None,
                   help="swipe: start ratio coordinate (e.g. 0.5,0.8); on Android the same point as --to with --ms 900 is a long press")
    p.add_argument("--to", default=None, help="swipe: end ratio coordinate")
    p.add_argument("--ms", type=int, default=300, help="swipe: duration (ms)")


ACTION = Action(name="swipe", device_use="mutate", run=_app_swipe, configure=configure)
