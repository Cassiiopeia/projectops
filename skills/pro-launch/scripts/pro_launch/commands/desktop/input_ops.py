"""Shared sequence for `desktop` input actions — re-find ref, dangerous buttons, no mouse, user intervention, result check (#985).

Press order
    1) Bring the window to front if it is not
    2) If the element supports a pattern, run it without the mouse     transport: invoke
    3) Otherwise check for user intervention, then use the mouse     transport: mouse
    4) Compare screens → screen_changed, wait until settled, then --shot
"""
from __future__ import annotations

import os
import time

import desktop_input

from pro_launch.commands.desktop.common import save_shot, screen_digest, settle, target_window
from pro_launch.runtime import desktop_state
from pro_launch.runtime.mutating import is_mutating_label

# Pattern priority for pressing (set_value, which enters values, is used by type)
PRESS_ACTIONS = ("invoke", "toggle", "select", "expand")
# Reason text the backend perform uses to say "the found element is not that element"
STALE_REASONS = ("element is gone", "element changed")


def stale_failure(detail: str) -> dict:
    return {"ok": False, "code": "ref_stale", "error": f"The {detail} since find",
            "next": "desktop find --text \"<text>\"  # number the elements again"}


def resolve_ref(be, ref: int) -> tuple[dict | None, dict | None, dict | None]:
    """(window, node, failure result). Matches the last tree/find ref against the current window list."""
    snap = desktop_state.load_snapshot()
    nodes = snap.get("nodes") or []
    node = next((n for n in nodes if n.get("ref") == ref), None)
    if node is None:
        return None, None, {"ok": False, "code": "ref_stale" if nodes else "ref_missing",
                            "error": f"ref {ref} is not in the last tree/find result",
                            "next": "desktop find --text \"<text>\"  # number the elements again"}
    saved = snap.get("window") or {}
    window = next((w for w in be.windows() if w["handle"] == saved.get("handle")), None)
    if window is None:
        return None, None, {"ok": False, "code": "ref_stale", "error": "The window of that ref is gone",
                            "next": "desktop windows"}
    return target_window(window), node, None


def close_only_failure(window_title: str) -> dict:
    """The Force Quit window: nothing but its close button, with no confirm flag to get past it."""
    return {"ok": False, "code": "mutating_blocked", "reason": "close_button_only", "window": window_title,
            "error": f"'{window_title}' can quit or resume apps; only its close button can be pressed",
            "ask_user": f"Please do that in '{window_title}' yourself, or let me close the window",
            "next": "desktop tree --window \"<title>\"  # the close button is the element with mutating: false"}


def close_only_window_refusal(window: dict, node: dict | None = None) -> dict | None:
    """None unless the target is a close-only window and the node is not its close button."""
    if not window.get("close_only") or (node or {}).get("close_button"):
        return None
    return close_only_failure(window.get("title") or "")


def close_only_keys_refusal(be) -> dict | None:
    """Keys go to the window in front: Enter there would press Force Quit."""
    front = next((w for w in be.windows() if w.get("close_only") and w.get("foreground")), None)
    return close_only_failure(front.get("title") or "") if front else None


def close_only_point_refusal(be, x: int, y: int) -> dict | None:
    """A mouse click lands on the topmost window, so no point inside a close-only window is clickable."""
    for window in (w for w in be.windows() if w.get("close_only")):
        x1, y1, x2, y2 = window["bounds"]
        if x1 <= x <= x2 and y1 <= y <= y2:
            return close_only_failure(window.get("title") or "")
    return None


def mutating_refusal(node: dict, is_confirmed: bool) -> dict | None:
    if node.get("mutating") and not is_confirmed:
        return {"ok": False, "code": "mutating_blocked", "element": desktop_input.public_node(node),
                "error": f"'{node.get('text')}' changes something that is hard to undo",
                "ask_user": f"Pressing '{node.get('text')}' will make a change. Shall I press it?",
                "next": f"desktop click --ref {node.get('ref')} --confirm-mutating  # only after the user agrees"}
    if not node.get("enabled", True):
        return {"ok": False, "code": "element_disabled", "element": desktop_input.public_node(node),
                "error": f"'{node.get('text')}' is disabled", "next": "desktop wait --settle, then find again"}
    return None


def named_action_refusal(node: dict, name: str, is_confirmed: bool) -> dict | None:
    """`click --action` — judged by action name, not node text (a banner body is not a button)."""
    names = node.get("named_actions") or []
    if name not in names:
        return {"ok": False, "code": "action_not_found", "candidates": names, "element": desktop_input.public_node(node),
                "error": f"'{node.get('text')}' has no action named {name!r}",
                "next": f"desktop click --ref {node.get('ref')} --action \"<one of candidates>\""}
    if is_mutating_label(name, is_desktop=True) and not is_confirmed:
        return {"ok": False, "code": "mutating_blocked", "element": desktop_input.public_node(node), "action": name,
                "error": f"'{name}' on '{node.get('text')}' changes something that is hard to undo",
                "ask_user": f"Pressing '{name}' on '{node.get('text')}' will make a change. Shall I press it?",
                "next": f"desktop click --ref {node.get('ref')} --action \"{name}\" --confirm-mutating  # only after the user agrees"}
    return None


# input_detected value from user-intervention detection → message to the person
TAKEOVER_WORDS = {"mouse": "moved the mouse", "keyboard": "typed on the keyboard",
                  "keyboard_or_mouse": "used the keyboard or mouse"}
# Shown with every user_interrupted: how to go on when the user says to work while they keep using the computer
IGNORE_INPUT_HINT = ("If the user says to go on even while input keeps arriving, run "
                     "`desktop session resume --ignore-user-input`: this session then stops pausing on user input")
# Continuous-input probe: samples of the OS idle clock taken this far apart; every one under the limit means input never paused
CONTINUOUS_PROBE_SAMPLES = 5
CONTINUOUS_PROBE_INTERVAL_SECONDS = 0.12
CONTINUOUS_IDLE_LIMIT_SECONDS = 0.5


def interrupted(input_detected: str, did_not: str, **extra) -> dict:
    """Pause the session and build a user_interrupted result (mouse and keyboard alike)."""
    words = TAKEOVER_WORDS.get(input_detected, TAKEOVER_WORDS["keyboard_or_mouse"])
    desktop_state.touch_session(paused=True, paused_by=input_detected)
    return {"ok": False, "code": "user_interrupted", "input_detected": input_detected, **extra,
            "error": f"The user {words}, so I did not {did_not}",
            "ask_user": f"You {words} while I was working. May I continue?",
            "next": "desktop session resume  # only after the user agrees", "hint": IGNORE_INPUT_HINT}


def continuous_input_interrupted(idle_samples: list[float]) -> dict:
    """Input that never pauses while the cursor stays still: usually a device (a gamepad, a stuck key), not a person."""
    desktop_state.touch_session(paused=True, paused_by="continuous")
    return {"ok": False, "code": "user_interrupted", "input_detected": "continuous",
            "idle_samples": [round(x, 2) for x in idle_samples],
            "error": "Input keeps arriving without a pause while the mouse cursor does not move, so I did not continue. "
                     "This is usually a connected device (a gamepad or controller, a stuck key), not a person",
            "ask_user": "Something keeps sending input without a pause (a gamepad or a stuck key, for example) "
                        "while the mouse is not moving. May I continue anyway while it keeps sending input?",
            "next": "desktop session resume --ignore-user-input  # only after the user agrees",
            "hint": "Unplugging the device that keeps sending input also clears it"}


def is_continuous_input(be) -> tuple[bool, list[float]]:
    """(input never paused during the probe and the cursor stayed put, idle samples).

    A person typing pauses between keys; a drifting gamepad resets the OS idle clock about every 0.1 s.
    """
    cursor_before = be.cursor()
    samples: list[float] = []
    for index in range(CONTINUOUS_PROBE_SAMPLES):
        if index:
            time.sleep(CONTINUOUS_PROBE_INTERVAL_SECONDS)
        idle, is_available = user_input_check(be)
        if not is_available:
            return False, samples
        samples.append(idle)
    cursor_after = be.cursor()
    is_still = cursor_before is not None and not desktop_input.cursor_moved_by_user(list(cursor_before), cursor_after)
    return is_still and all(x < CONTINUOUS_IDLE_LIMIT_SECONDS for x in samples), samples


def user_input_check(be) -> tuple[float | None, bool]:
    """(seconds since last user input, is detectable). (None, False) if the OS cannot tell — does not block."""
    try:
        idle = be.seconds_since_user_input()
    except Exception:   # noqa: BLE001 — detection is a secondary safeguard, so failure never blocks input (#985)
        idle = None
    return idle, idle is not None


def is_reply_to_agent(be) -> bool:
    """Is the front window the terminal/IDE/Claude app that launched this CLI — keys typed there answer the agent, not intervention."""
    front = next((w for w in be.windows() if w.get("foreground")), None)
    if not front or not front.get("pid"):
        return False
    return int(front["pid"]) in desktop_input.ancestor_pids(os.getpid(), be.parent_by_pid())


def keyboard_takeover_refusal(be, session: dict) -> dict | None:
    """If the user pressed a key after our last input (last_used), pause the session (#985).

    None if undetectable (fail open), or when the user let this session ignore their input (`--ignore-user-input`).
    Answers typed into the agent terminal (approval "yes" etc.) are let through.
    """
    if session.get("ignore_user_input"):
        return None
    idle, is_available = user_input_check(be)
    if not is_available:
        return None
    baseline = session.get("last_used") or session.get("started_at")
    if not desktop_input.user_input_after(baseline, idle, time.time()) or is_reply_to_agent(be):
        return None
    is_continuous, samples = is_continuous_input(be)
    if is_continuous:
        return continuous_input_interrupted(samples)
    return interrupted(be.user_input_kind or "keyboard_or_mouse", "continue",
                       idle_seconds=round(idle, 2))


def guarded_mouse_click(be, x: int, y: int, is_double: bool = False) -> tuple[bool, str, dict | None]:
    """If the user is using the mouse, do not press; pause the session. (success, reason, failure result)"""
    refusal = close_only_point_refusal(be, x, y)
    if refusal:
        return False, "close button only", refusal
    session = desktop_state.my_session() or {}
    if not session.get("ignore_user_input") and desktop_input.cursor_moved_by_user(session.get("last_cursor"), be.cursor()):
        return False, "user moved the mouse", interrupted("mouse", "click")
    ok, detail = be.mouse_click(x, y, is_double=is_double)
    desktop_state.touch_session(last_cursor=[x, y])
    return ok, detail, None


def press_node(be, window: dict, node: dict) -> tuple[bool, str, str, dict | None]:
    """(success, reason, transport, failure result). Avoids the mouse when a pattern exists."""
    for action in (a for a in PRESS_ACTIONS if a in (node.get("actions") or [])):
        ok, detail = be.perform(window, node, action)
        if detail in STALE_REASONS:
            return False, detail, "invoke", stale_failure(detail)
        if ok:
            desktop_state.touch_session()
            return True, detail, "invoke", None
        # This pattern failed — next pattern, then the mouse
    ok, detail, failure = guarded_mouse_click(be, *node["center"])
    return ok, detail, "mouse", failure


def keys_target_refusal(be, window: dict) -> dict | None:
    """Before sending keys — is the system window (banner, popup) really in front? Otherwise keys go to the app the user was using."""
    if not window.get("overlay"):
        return None
    now = next((w for w in be.windows() if w["handle"] == window["handle"]), None)
    if now and now.get("foreground"):
        return None
    return {"ok": False, "code": "focus_failed", "window": window.get("title"),
            "error": "This system window cannot take keyboard focus, so keys would go to another app",
            "next": "desktop find --window overlay --text \"<button>\"  # press its buttons instead"}


def ensure_front(be, window: dict) -> dict | None:
    if window.get("elevated"):
        return {"ok": False, "code": "elevated_window", "window": window.get("title"),
                "error": "This window runs as administrator; Windows blocks input from this session",
                "ask_user": f"'{window.get('title')}' runs as administrator. Please press it yourself"}
    if window.get("foreground"):
        return None
    ok, detail = be.focus(window)
    return None if ok else {"ok": False, "code": "focus_failed", "error": detail,
                            "next": "Ask the user to click the window once, then retry"}


def finish(be, args, region: list[int] | None, before: str | None, payload: dict) -> dict:
    """Attach screen change, wait and --shot."""
    changed, waited = settle(be, region, before)
    payload.update(screen_changed=changed, settle_seconds=waited)
    if changed is False:
        payload["hint"] = "Nothing changed on screen — pick another candidate"
    if getattr(args, "shot", None):
        payload["shot"] = save_shot(be, args, region, args.shot)
    return payload


def before_digest(be, region: list[int] | None) -> str | None:
    return screen_digest(be, region)
