"""`desktop doctor` — checks dependencies, permissions, agent environment, pending permission prompts and the input session.

Each check is one entry in CHECKS: a function (context) > {name, status: ok|warn|fail, summary, ...}.
Only `fail` makes doctor not ok; `warn` informs (listed in `warnings`) and never blocks.
"""
from __future__ import annotations

import re

from pro_launch.commands.desktop.common import load_backend, window_candidate
from pro_launch.commands.desktop.host_app import permission_guidance
from pro_launch.commands.desktop.input_ops import user_input_check
from pro_launch.registry import Action
from pro_launch.runtime import agent_env, desktop_state
from pro_launch.runtime.output import out

# Text of OS prompts asking the user to let one app control or access another (macOS Automation and privacy, en/ko).
# A new wording or language is one entry
PERMISSION_PROMPT_PATTERNS = (
    re.compile(r"wants to control|would like to control", re.IGNORECASE),
    re.compile(r"would like to access|wants to access|wants access to", re.IGNORECASE),
    re.compile(r"제어하려고|접근하려고"),
)
# Elements read per overlay dialog while looking for prompt text (prompts are small)
PROMPT_SCAN_MAX_NODES = 60
PROMPT_SCAN_MAX_DEPTH = 8
# Characters of prompt text kept in the result
PROMPT_TEXT_MAX_CHARS = 200


def check_permissions(context: dict) -> dict:
    missing = [k for k, granted in (context["ready"].get("permissions") or {}).items() if not granted]
    if not missing:
        return {"name": "permissions", "status": "ok", "summary": "OS permissions granted"}
    # Host app name, where to turn it on, and that only a person can
    return {"name": "permissions", "status": "fail", "missing": missing,
            "summary": f"missing {', '.join(missing)}", **permission_guidance(missing)}


def check_agent_environment(context: dict) -> dict:
    """Account-selecting agent variables leak into any terminal this agent opens (a sign-in lands in the wrong profile)."""
    selecting = agent_env.account_selecting_names()
    if not selecting:
        return {"name": "agent_environment", "status": "ok", "summary": "no account-selecting agent variables"}
    return {"name": "agent_environment", "status": "warn", "set": selecting,
            "summary": f"{', '.join(selecting)} set in this agent's environment and inherited by any terminal it opens",
            "recipe": agent_env.clean_terminal_command("<command or alias>"),
            "next": "Before any account or sign-in work in a terminal, open it with `recipe` (clean environment)"}


def check_permission_prompts(context: dict) -> dict:
    """Overlay dialogs that ask to let an app control or access another — they block osascript until answered."""
    prompts = [prompt for prompt in (_permission_prompt(context["be"], w) for w in context["windows"]
                                     if w.get("overlay") and w.get("overlay_kind") == "dialog") if prompt]
    if not prompts:
        return {"name": "permission_prompts", "status": "ok", "summary": "no pending permission prompts"}
    return {"name": "permission_prompts", "status": "warn", "prompts": prompts,
            "summary": f"{len(prompts)} permission prompt(s) waiting on screen",
            "ask_user": "A system prompt asks to let an app control or access another (see prompts). "
                        "May I press Allow, or would you answer it yourself?",
            "next": "ask the user before Allow; then desktop find --window overlay --text \"<button>\" "
                    "and click with --confirm-mutating only after a yes"}


def _permission_prompt(be, window: dict) -> dict | None:
    texts = [window.get("title") or ""]
    try:
        nodes = be.nodes(window, PROMPT_SCAN_MAX_NODES, PROMPT_SCAN_MAX_DEPTH) or []
    except Exception:   # noqa: BLE001 — an unreadable dialog is judged by its title alone
        nodes = []
    texts += [f"{n.get('text') or ''} {n.get('desc') or ''}".strip() for n in nodes]
    joined = " ".join(t for t in texts if t)
    if not any(pattern.search(joined) for pattern in PERMISSION_PROMPT_PATTERNS):
        return None
    return {**window_candidate(window), "text": joined[:PROMPT_TEXT_MAX_CHARS]}


# Checks that need the backend (OS libraries); a new check is one entry here
CHECKS = (check_permissions, check_permission_prompts, check_agent_environment)
# Checks that run even when the backend cannot load
BACKEND_FREE_CHECKS = (check_agent_environment,)


def _warnings(checks: list[dict]) -> list[str]:
    return [f"{c['name']}: {c['summary']}" for c in checks if c["status"] == "warn"]


def _next_step(checks: list[dict], failed: list[dict]) -> str | None:
    """A failing check's next step first (or None), then a warning's, then the usual first command."""
    if failed:
        return failed[0].get("next")
    return next((c["next"] for c in checks if c["status"] == "warn" and c.get("next")), "desktop windows")


def execute(args) -> int:
    be, failure = load_backend()
    holder = desktop_state.current_holder()
    session = {"held_by_me": bool(desktop_state.my_session()), "holder": holder.get("session") if holder else None,
               "purpose": holder.get("purpose") if holder else None}
    if failure:
        checks = [check({}) for check in BACKEND_FREE_CHECKS]
        return out({**failure, "session": session, "checks": checks, "warnings": _warnings(checks)})
    ready = be.readiness()
    windows = be.windows()
    context = {"be": be, "ready": ready, "windows": windows}
    checks = [check(context) for check in CHECKS]
    failed = [c for c in checks if c["status"] == "fail"]
    idle, is_available = user_input_check(be)
    keyboard = {"is_available": is_available, "kind": be.user_input_kind if is_available else None,
                "seconds_since_input": round(idle, 2) if is_available else None}
    payload = {"ok": not failed, "code": failed[0].get("code", "permission_missing") if failed else "ok",
               "platform": be.name, "readiness": ready, "keyboard_check": keyboard, "window_count": len(windows),
               "session": session, "checks": checks, "warnings": _warnings(checks),
               "summary": f"{be.name}: {len(windows)} windows"
                          + "".join(f", {c['summary']}" for c in checks if c["status"] != "ok"),
               "next": _next_step(checks, failed)}
    for check in failed:
        # A failing check's fields also sit at the top level, where callers read them (missing, grant, ask_user…)
        payload.update({k: v for k, v in check.items() if k not in ("name", "status", "summary") and k not in payload})
    return out(payload)


ACTION = Action(name="doctor", needs="nothing", run=execute, options=(), device_use="none",
                help="Check packages, OS permissions, agent environment, permission prompts and the input session",
                example="desktop doctor")
