"""`desktop` — read and press programs on the PC screen (installer wizards, OS dialogs, desktop apps) (#985).

Pages inside a browser belong to `web`, emulators and simulators to `app`. This covers every other window.

The safety gate lives only in this file (action declaration `device_use`).
    read    checks dependencies only — window list, tree, capture, wait
    mutate  + not a secure screen (UAC, lock) + this session holds the input session + not paused
            + no user key input since our last input (mouse included on Windows)
            --allow-keychain-prompt lets a macOS keychain-access prompt through, nothing else (#1226)
    none    the action decides itself (setup, doctor, session)
OS differences are all handled by the backend in `scripts/desktop_input.py`. Adding an action never changes this file.
"""
from __future__ import annotations

import argparse

from desktop_backends.macos_nodes import SECURE_PROMPT_KEYCHAIN

from pro_launch.commands.desktop import actions as _actions
from pro_launch.commands.desktop.common import load_backend
from pro_launch.commands.desktop.host_app import host_app_label, find_host_app
from pro_launch.commands.desktop.input_ops import IGNORE_INPUT_HINT, TAKEOVER_WORDS, keyboard_takeover_refusal
from pro_launch.commands.desktop.options import ALWAYS_OPTIONS, MAX_TIMEOUT_SECONDS, SHARED_OPTIONS
from pro_launch.registry import Command, action_usage_lines, add_action_parsers, discover_actions
from pro_launch.runtime import desktop_state
from pro_launch.runtime.context import MEMORY_CTX, project_root
from pro_launch.runtime.output import add_response_fields, out, set_area

ACTIONS = discover_actions(_actions)


def configure(p) -> None:
    add_action_parsers(p, ACTIONS, SHARED_OPTIONS, always=ALWAYS_OPTIONS)
    p.formatter_class = argparse.RawDescriptionHelpFormatter
    p.description = "Drive programs on this computer's screen, one action per call — options per action: desktop <action> --help"
    p.epilog = "Options per action:\n" + "\n".join(action_usage_lines(p))


def secure_prompt_gate(be, ready: dict, args) -> tuple[dict | None, dict | None]:
    """A secure prompt is in front. (refusal, keychain verdict). Default refuses; the flag passes a keychain prompt only."""
    if not getattr(args, "allow_keychain_prompt", False):
        refusal = {"ok": False, "code": "needs_user", "reason": "secure_desktop",
                   "error": "A security prompt is in front (Windows: UAC, sign-in, Ctrl+Alt+Del · macOS: a password or "
                            "keychain prompt from SecurityAgent, the login window). Only a person can answer it",
                   "ask_user": "Please answer the security prompt on the screen, then tell me when it is done",
                   "next": "desktop windows  # after the user says it is done"}
        if be.name == "macos":
            refusal["keychain_hint"] = ("A macOS keychain-access prompt may be answered with --allow-keychain-prompt, "
                                        "only after the user said yes in this conversation for this prompt")
        return refusal, None
    # Windows consent prompts are never classified — they stay person-only
    verdict = ({"kind": "unknown", "reason": "a Windows consent prompt is in front"} if ready.get("consent_prompt")
               else be.secure_prompt_verdict(ready))
    if verdict.get("kind") != SECURE_PROMPT_KEYCHAIN:
        return {"ok": False, "code": "secure_prompt_not_keychain", "secure_prompt": verdict.get("kind"),
                "reason": verdict.get("reason"),
                "error": f"--allow-keychain-prompt only unlocks a macOS keychain-access prompt; this one is "
                         f"{verdict.get('kind')} ({verdict.get('reason')}). Only a person can answer it",
                "ask_user": "Please answer the security prompt on the screen, then tell me when it is done",
                "next": "desktop windows  # after the user says it is done"}, None
    if args.action == "type" and not (getattr(args, "text_env", None) or getattr(args, "cred", None)):
        # Plain --text would leave the keychain password in the command line and logs
        return {"ok": False, "code": "secret_requires_cred", "secure_prompt": SECURE_PROMPT_KEYCHAIN,
                "error": "Text for a keychain prompt goes in only through --cred or --text-env",
                "next": f"desktop type --ref {getattr(args, 'ref', '<n>')} --text-env VAR --allow-keychain-prompt"}, None
    return None, verdict


def approve_keychain_prompt(args, verdict: dict) -> None:
    """Record the approval on the result; a click by ref on the prompt itself needs no --confirm-mutating too."""
    add_response_fields({"secure_prompt": SECURE_PROMPT_KEYCHAIN, "approved_by_flag": True,
                         "secure_prompt_reason": verdict.get("reason")})
    if args.action == "click" and getattr(args, "ref", None) is not None:
        snapshot_pid = (desktop_state.load_snapshot().get("window") or {}).get("pid")
        if snapshot_pid in (verdict.get("pids") or []):
            args.confirm_mutating = True


def input_gate(be, args=None) -> dict | None:
    """Before an action that changes the screen. Failure result if blocked, None if allowed."""
    ready = be.readiness()
    keychain_verdict = None
    if ready.get("secure_desktop") or ready.get("consent_prompt"):
        refusal, keychain_verdict = secure_prompt_gate(be, ready, args)
        if refusal:
            return refusal
    refusal = _session_gate(be, ready)
    if refusal is None and keychain_verdict:
        approve_keychain_prompt(args, keychain_verdict)
    return refusal


def _session_gate(be, ready: dict) -> dict | None:
    """Lock screen, permissions, input session and user takeover."""
    if ready.get("locked"):
        return {"ok": False, "code": "screen_locked", "error": "The screen is locked",
                "ask_user": "Please unlock the screen, then tell me when it is done"}
    missing = [k for k, granted in (ready.get("permissions") or {}).items() if not granted]
    if missing:
        # Click and type compare screens before/after, so screen recording is needed too — hosts with only Accessibility on stop here
        return {"ok": False, "code": "permission_missing", "missing": missing,
                "error": f"macOS has not granted {', '.join(missing)} to {host_app_label(find_host_app())}. "
                         "click · type · press · focus need both Accessibility and Screen Recording",
                "next": "desktop doctor  # names the host app and where a person turns it on"}
    holder = desktop_state.current_holder()
    mine = desktop_state.my_session()
    if mine is None:
        if holder:
            return {"ok": False, "code": "desktop_busy", "holder": holder.get("session"),
                    "purpose": holder.get("purpose"),
                    "error": "Another session is using this computer's keyboard and mouse",
                    "next": "desktop session status  # wait, or ask the user"}
        return {"ok": False, "code": "desktop_session_required",
                "error": "Start an input session first — it tells the user this session will use the keyboard and mouse",
                "next": "desktop session start --purpose \"<why>\""}
    if mine.get("paused"):
        paused_by = mine.get("paused_by") or "mouse"
        if paused_by == "continuous":
            return {"ok": False, "code": "user_interrupted", "input_detected": paused_by,
                    "error": "The input session is paused because input kept arriving without a pause",
                    "ask_user": "Something keeps sending input without a pause (a gamepad or a stuck key, for example). "
                                "May I continue anyway while it keeps sending input?",
                    "next": "desktop session resume --ignore-user-input  # only after the user agrees"}
        words = TAKEOVER_WORDS.get(paused_by, TAKEOVER_WORDS["keyboard_or_mouse"])
        return {"ok": False, "code": "user_interrupted", "input_detected": paused_by,
                "error": f"The input session is paused because the user {words}",
                "ask_user": f"You {words} while I was working. May I continue?",
                "next": "desktop session resume  # only after the user agrees", "hint": IGNORE_INPUT_HINT}
    return keyboard_takeover_refusal(be, mine)


def cmd_desktop(args) -> int:
    MEMORY_CTX["root"] = project_root(args)
    set_area("desktop", MEMORY_CTX["root"])
    if getattr(args, "timeout", None) and args.timeout > MAX_TIMEOUT_SECONDS:
        return out({"ok": False, "code": "timeout_too_large",
                    "error": f"--timeout is in seconds (max {MAX_TIMEOUT_SECONDS})"})
    action = ACTIONS[args.action]
    args.backend = None
    if action.device_use in ("read", "mutate"):
        be, failure = load_backend()
        if failure:
            return out(failure)
        if action.device_use == "mutate":
            refusal = input_gate(be, args)
            if refusal:
                return out({**refusal, "platform": be.name, "action": args.action})
        args.backend = be
    return action.run(args)


COMMANDS = [Command(name="desktop",
                    help="Drive programs on this computer's screen (installers, OS dialogs, desktop apps): "
                         "windows, tree, find, click, type, press, shot, wait — input only inside a session",
                    run=cmd_desktop, configure=configure)]
