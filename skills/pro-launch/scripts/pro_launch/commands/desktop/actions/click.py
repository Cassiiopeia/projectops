"""`desktop click` — press by ref (no mouse by default). Only screens without a tree use --at 0~1 ratios."""
from __future__ import annotations

import desktop_input
from app_input import parse_ratio

from pro_launch.commands.desktop.common import compare_region, pick_window, public_window
from pro_launch.commands.desktop.input_ops import (STALE_REASONS, before_digest, close_only_window_refusal,
                                                   ensure_front, finish,
                                                   guarded_mouse_click, mutating_refusal, named_action_refusal,
                                                   press_node, resolve_ref, stale_failure)
from pro_launch.runtime import desktop_state
from pro_launch.registry import Action
from pro_launch.runtime.output import out


def _click_at(be, args) -> int:
    at = parse_ratio(args.at)
    if not at:
        return out({"ok": False, "code": "bad_ratio",
                    "error": "--at is a 0-1 ratio inside the window (e.g. 0.5,0.8). Pixels are not accepted"})
    window, failure = pick_window(be, args.window, args.window_id)
    if failure:
        return out(failure)
    failure = ensure_front(be, window)
    if failure:
        return out(failure)
    if not args.confirm_mutating:
        # Pressing a spot with unknown text means the effect cannot be judged — ask the person first
        return out({"ok": False, "code": "mutating_blocked", "reason": "unknown_target",
                    "error": "A ratio click cannot tell what it presses",
                    "ask_user": "I need to click a spot I cannot read as a button. Shall I click it?",
                    "next": f"desktop click --at {args.at} --window-id {window['handle']} --confirm-mutating"})
    region = window["bounds"]
    before = before_digest(be, region)
    x, y = desktop_input.ratio_point(region, *at)
    ok, detail, failure = guarded_mouse_click(be, x, y, is_double=args.double)
    if failure:
        return out(failure)
    payload = {"ok": ok, "code": "ok" if ok else "click_failed", "transport": "mouse", "detail": detail,
               "window": public_window(window), "point": [x, y],
               "summary": f"Clicked {args.at} in {window['title'][:40]}" if ok else detail,
               "next": "desktop tree  # read the new screen"}
    return out(finish(be, args, region, before, payload) if ok else payload)


def execute(args) -> int:
    be = args.backend
    if args.at:
        return _click_at(be, args)
    if args.ref is None:
        return out({"ok": False, "code": "target_required", "error": "Needs --ref <n> (from find/tree) or --at x,y",
                    "next": "desktop find --text \"<text>\""})
    window, node, failure = resolve_ref(be, args.ref)
    if failure:
        return out(failure)
    refusal = (close_only_window_refusal(window, None if args.named_action else node)
               or (named_action_refusal(node, args.named_action, args.confirm_mutating) if args.named_action
                   else mutating_refusal(node, args.confirm_mutating)))
    failure = refusal or ensure_front(be, window)
    if failure:
        return out(failure)
    region = compare_region(window, node)
    before = before_digest(be, region)
    if args.named_action:
        ok, detail = be.perform(window, node, f"named:{args.named_action}")
        if detail in STALE_REASONS:
            return out(stale_failure(detail))
        transport = "invoke"
        if ok:
            desktop_state.touch_session()
    else:
        ok, detail, transport, failure = press_node(be, window, node)
        if failure:
            return out(failure)
    payload = {"ok": ok, "code": "ok" if ok else "click_failed", "transport": transport, "detail": detail,
               "element": desktop_input.public_node(node), "window": public_window(window),
               "summary": f"Pressed '{args.named_action or node.get('text')}' ({transport})" if ok else detail,
               "next": "desktop tree  # read the new screen"}
    return out(finish(be, args, region, before, payload) if ok else payload)


def configure(p) -> None:
    p.add_argument("--ref", type=int, default=None, help="number from the last find/tree")
    p.add_argument("--at", default=None, help="0-1 ratio inside the window, only when there is no element")
    p.add_argument("--double", action="store_true", help="--at: double click")
    # Change dest — args.action is desktop's action name (click); overwriting it loses the action
    p.add_argument("--action", dest="named_action", default=None,
                   help="press a named hidden button of the element (named_actions, e.g. a notification's Close)")


ACTION = Action(name="click", needs="nothing", run=execute, configure=configure,
                options=("window", "shot", "confirm", "keychain"), device_use="mutate",
                help="Press an element by ref (no mouse when possible); --at only for screens without elements",
                example="desktop click --ref 3 --shot after_next")
