"""Subcommands: each returns one payload dict"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from linkedin_ops import browser, drafts, history, projectops_paths, recipes, store

TERMS_NOTICE = ("LinkedIn's User Agreement forbids automated access and posting. This skill works one confirmed action "
                "at a time, at low frequency; using it is at the user's own risk and can lead to account restriction.")


def _engine_plan(draft: dict, mode: str) -> dict:
    recipe = recipes.load(draft["action"])
    editor = next((s["param"] for s in recipe["steps"] if s["do"] == "fill_editor"), None)
    shot = projectops_paths.temp_dir(store.SKILL_FOLDER) / f"{draft['id']}-{mode}.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    return {"mode": mode, "url": draft["url"], "steps": recipe["steps"], "final": recipe["final"],
            "success": recipe["success"], "not_kept": recipe.get("not_kept", []), "editor_param": editor,
            "values": draft["values"], "image": draft.get("image"), "image_hash": draft.get("image_hash"),
            "screenshot": str(shot), "stamp": f"{draft['id']}:{drafts.confirm_code(draft)}",
            "filled_path": draft.get("filled_path", "")}


def config_command(args) -> dict:
    if args.action == "show":
        return {"settings": store.settings(), "section": store.CONFIG_SECTION, "next": "config set --key K --value V"}
    if not args.key:
        return {"ok": False, "code": "bad_args", "error": "config set and unset need --key"}
    if args.action == "set" and args.value is None:
        return {"ok": False, "code": "bad_args", "error": "config set needs --value"}
    values = store.change_setting(args.key, args.value if args.action == "set" else None)
    return {"settings": values, "summary": f"{args.key} {'saved' if args.action == 'set' else 'removed'}"}


def doctor_command(args) -> dict:
    launch, problem = None, None
    try:
        launch = browser.launch_command()[1]
    except browser.BrowserError as error:
        problem = str(error)
    return {"ok": launch is not None, "code": "ok" if launch else "launch_not_found", "error": problem,
            "settings": store.settings(), "launch_cli": launch, "base_url": recipes.base_url(),
            "submits_last_24h": len(history.submit_times()), "terms": TERMS_NOTICE,
            "next": "login" if launch else "install the projectops plugin"}


def login_command(args) -> dict:
    """Open the window; the user signs in by hand. No password is read or typed here"""
    reply = browser.open_window("/feed/")
    if not reply.get("ok"):
        return {"ok": False, "code": str(reply.get("code")), "error": reply.get("error"), "next": "doctor"}
    return {"summary": "browser window opened", "terms": TERMS_NOTICE,
            "ask_user": "Sign in to LinkedIn yourself in the browser window that just opened, then tell me.",
            "next": "status"}


def status_command(args) -> dict:
    result = browser.run_engine({"mode": "status"})
    logged_in = result.get("is_logged_in", False)
    return {**result, "summary": "signed in" if logged_in else "not signed in",
            "next": "actions" if logged_in else "login"}


def close_command(args) -> dict:
    reply = browser.launch(["close"])
    return {"ok": bool(reply.get("ok")), "code": str(reply.get("code", "ok")), "summary": reply.get("summary")}


def actions_command(args) -> dict:
    seen = history.worked()
    rows = []
    for name in recipes.action_names():
        rows.append({"action": name, "summary": recipes.load(name)["summary"],
                     "last_filled_here": seen.get(name, {}).get("last_fill"),
                     "last_submitted_here": seen.get(name, {}).get("last_submit")})
    return {"actions": rows, "reads": ["honors", "certifications", "comments"], "next": "show <action>"}


def show_command(args) -> dict:
    return {"action": args.action, "recipe": recipes.load(args.action), "worked": history.worked().get(args.action),
            "notes": history.notes()}


def prepare_command(args) -> dict:
    text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8-sig")
    values = json.loads(text)
    if not isinstance(values, dict):
        return {"ok": False, "code": "bad_input", "error": "the input must be a JSON object of fields"}
    drafts.prune()
    draft = drafts.build(args.action, values)
    return {"draft": draft["id"], "preview": drafts.preview(draft), "confirm_code": drafts.confirm_code(draft),
            "summary": "draft stored; nothing was entered or sent",
            "next": f"show the preview to the user as is, then fill {draft['id']}"}


def fill_command(args) -> dict:
    draft = drafts.load(args.draft)
    if draft["status"] not in ("prepared", "filled"):
        return {"ok": False, "code": "draft_used", "error": f"the draft is {draft['status']}", "next": "prepare again"}
    with store.single_action_lock():
        result = browser.run_engine(_engine_plan(draft, "fill"))
    history.log_run({"action": draft["action"], "stage": "fill", "draft": draft["id"], "ok": result.get("ok"),
                     "code": result.get("code"), "step": result.get("step"), "matched": result.get("matched")})
    if not result.get("ok"):
        return {**result, "next": "look with pro-launch `web inspect`, record a fix with `override`, then fill again"}
    draft["status"], draft["filled_path"] = "filled", result["url_path"]
    drafts.save(draft)
    if not recipes.is_local_site():
        history.record_worked(draft["action"], "fill", result["url_path"], result["matched"])
    code = drafts.confirm_code(draft)
    return {**result, "draft": draft["id"], "preview": drafts.preview(draft), "confirm_code": code,
            "summary": "form filled; nothing saved or sent yet",
            "next": f"after the user says yes: submit {draft['id']} --confirm {code}"}


def submit_command(args) -> dict:
    draft = drafts.load(args.draft)
    if draft["status"] != "filled":
        return {"ok": False, "code": "not_ready", "error": f"the draft is {draft['status']}",
                "next": "fill it first" if draft["status"] == "prepared" else "check the site; prepare a new draft"}
    if args.confirm != drafts.confirm_code(draft):
        return {"ok": False, "code": "confirm_mismatch", "error": "the code does not match the content the user saw",
                "next": "show the preview again and use its confirm_code"}
    with store.single_action_lock():
        refusal = history.pacing_refusal(store.settings(), recipes.is_local_site())
        if refusal:
            return refusal
        if drafts.load(draft["id"])["status"] != "filled":
            return {"ok": False, "code": "not_ready", "error": "another call already used this draft"}
        # Recorded as used before the click: if this process dies, the draft is never sent twice
        draft["status"] = "unknown"
        drafts.save(draft)
        try:
            result = browser.run_engine(_engine_plan(draft, "submit"))
        except browser.BrowserError as error:
            if error.code == "browser_not_open":
                draft["status"] = "filled"
                drafts.save(draft)
            elif not recipes.is_local_site():
                history.record_submit()
            raise
        if result.get("pressed") and not recipes.is_local_site():
            history.record_submit()
    if not result.get("pressed"):
        draft["status"] = "filled"
    elif result.get("confirmed"):
        draft["status"] = "done"
        if not recipes.is_local_site():
            history.record_worked(draft["action"], "submit", result.get("url_path", ""), {})
    drafts.save(draft)
    history.log_run({"action": draft["action"], "stage": "submit", "draft": draft["id"], "status": draft["status"],
                     "code": result.get("code")})
    if not result.get("pressed"):
        return {**result, "next": f"fill {draft['id']} again"}
    if not result.get("confirmed"):
        return {"ok": False, "code": "result_unknown", "screenshot": result.get("screenshot"),
                "error": "the button was pressed but the page shows no proof of the result",
                "next": "do not send again; ask the user to check the site"}
    return {"summary": "done and confirmed on the page", "screenshot": result.get("screenshot"), "draft": draft["id"]}


def read_command(args) -> dict:
    data = json.loads(recipes.RECIPES_PATH.read_text(encoding="utf-8"))["reads"][args.what]
    url = data["url"]
    if args.what == "comments":
        if not args.url:
            return {"ok": False, "code": "bad_args", "error": "read comments needs --url"}
        url = recipes.post_path(args.url)
    with store.single_action_lock():
        return browser.run_engine({"mode": "read", "kind": args.what, "url": url, "selectors": data.get("selectors")})


def drafts_command(args) -> dict:
    return {"drafts": drafts.summaries()}


def discard_command(args) -> dict:
    drafts.discard(args.draft)
    return {"summary": "draft removed"}


def history_command(args) -> dict:
    return {"runs": history.recent_runs(), "worked": history.worked(), "submits_last_24h": len(history.submit_times()),
            "notes": history.notes()}


def note_command(args) -> dict:
    history.add_note(args.text)
    return {"summary": "noted", "file": str(history.notes_path())}


def override_command(args) -> dict:
    names = [n.strip() for n in args.names.split("|") if n.strip()] if args.names else None
    recipe = recipes.set_override(args.action, args.step, names, args.url, args.reset)
    return {"action": args.action, "recipe": recipe, "summary": "saved on this computer"}
