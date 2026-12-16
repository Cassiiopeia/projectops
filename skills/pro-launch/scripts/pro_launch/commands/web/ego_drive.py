"""`web open|goto|text|download|close --engine ego` — run one short ego-browser script per call (#1350).

Ego Lite carries the person's own logins, so the engine is only used when named and, the first time per repo and
session, confirmed with --confirm-own-logins. It cannot block writing requests: read-only is not enforced there.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pro_launch.commands.web.actions.download import download_path
from pro_launch.commands.web.actions.text import grep_lines
from pro_launch.commands.web.targets import is_mutating_target
from pro_launch.runtime import ego_engine
from pro_launch.runtime.context import project_root
from pro_launch.runtime.output import out
from pro_launch.runtime.session_identity import ANONYMOUS_SESSION, session_identity
from common.projectops_paths import temp_dir, work_dir

STATE_FILE_NAME = "ego-web.json"
# Extra time (seconds) on top of --timeout for Ego Lite to start the script and answer
SCRIPT_MARGIN_SECONDS = 30
CLEANUP_TIMEOUT_SECONDS = 20
SPACE_MARK, RESULT_MARK = "PLSPACE ", "PLRESULT "
READ_ONLY_NOTICE = "read-only is not enforced here (Ego Lite cannot block writing requests)"
ASK_USER_TEXT = "this opens the page with their own logins in Ego Lite"
# Options of the default engine that have no meaning in Ego Lite
UNSUPPORTED_OPTIONS = ("headed", "new_tab", "tab_name", "front", "ignore_cert_errors", "no_stealth",
                       "no_service_workers", "profile", "need", "frame", "ref")

# Script head: find the stored space (never take over one the user controls) or create one for `open`
SPACE_SCRIPT = """
const input = %s;
const reply = (value) => console.log("PLRESULT " + JSON.stringify(value));
const entry = input.space === null ? undefined : (await listTaskSpaces()).find((s) => s.id === input.space);
if (entry && entry.ownership !== "agent") { reply({ ok: false, code: "ego_user_control" }); process.exit(0); }
if (!entry && input.action !== "open") { reply({ ok: false, code: "ego_space_gone" }); process.exit(0); }
if (input.action === "close") { await (await taskSpace(input.space)).finish({ keep: [] }); reply({ ok: true }); process.exit(0); }
const task = await taskSpace(entry ? input.space : input.spaceName);
console.log("PLSPACE " + task.spaceId);
const page = (await task.pages())[0] ?? (await task.newPage());
"""
ACTION_SCRIPTS = {
    "navigate": """
await page.goto(input.url, { timeout: input.timeoutMs });
reply({ ok: true, url: await page.url(), title: await page.title() });
""",
    "text": """
const text = await page.evaluate((selector) => {
  const element = selector ? document.querySelector(selector) : document.body;
  return element ? element.innerText : null;
}, input.selector);
reply({ ok: true, text, url: await page.url(), title: await page.title() });
""",
    "describe": """
const target = await page.evaluate((selector) => {
  const byText = selector.startsWith("text=") ? selector.slice(5) : null;
  const element = byText === null ? document.querySelector(selector)
    : [...document.querySelectorAll("a,button,input,[role=button],[role=link]")]
        .find((e) => (e.innerText || e.value || "").includes(byText));
  if (!element) return null;
  element.setAttribute("data-projectops-download", "1");
  return { tag: element.tagName.toLowerCase(), role: element.getAttribute("role"), href: element.getAttribute("href"),
    text: (element.innerText || element.value || "").trim().slice(0, 120),
    aria: element.getAttribute("aria-label") || element.getAttribute("title") };
}, input.selector);
reply({ ok: true, target });
""",
    "download": """
const waiting = page.waitForEvent("download", { timeout: input.timeoutMs });
await page.click('[data-projectops-download="1"]');
const download = await waiting;
await download.saveAs(input.saveAs);
reply({ ok: true, suggested: download.suggestedFilename(), url: await page.url() });
""",
}


def without_query(text: str) -> str:
    """Error text without address query strings (they can name a person or a session)"""
    words = []
    for word in str(text).split():
        parts = urlsplit(word.strip("\"'")) if "://" in word else None
        words.append(urlunsplit(parts._replace(query="", fragment="")) if parts else word)
    return " ".join(words)[:300]


def _state_path() -> Path:
    return work_dir("launch") / STATE_FILE_NAME


def _read_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_entry(key: str, entry: dict | None) -> None:
    state = _read_state()
    if entry is None:
        state.pop(key, None)
    else:
        state[key] = entry
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state), encoding="utf-8")


def _marked(printed, mark: str) -> str | None:
    if isinstance(printed, bytes):
        printed = printed.decode("utf-8", "replace")
    found = [line[len(mark):] for line in (printed or "").splitlines() if line.startswith(mark)]
    return found[-1] if found else None


def _run_script(command: str, action: str, values: dict, timeout_seconds: int) -> tuple[dict, int | None]:
    """(script result, space id it reported). A result with ok False and code ego_timeout / ego_failed on a crash"""
    script = SPACE_SCRIPT % json.dumps(values) + ACTION_SCRIPTS.get(action, "")
    try:
        # ego-browser prints the script's console.log on stderr: read both streams as one
        done = subprocess.run([command, "nodejs"], input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout_seconds)
        printed = done.stdout
        errors = "\n".join(line for line in printed.splitlines() if not line.startswith(("[ego-browser:notice]", "PL")))
        failure = {"ok": False, "code": "ego_failed", "error": without_query(errors)}
    except subprocess.TimeoutExpired as expired:
        printed = expired.stdout
        failure = {"ok": False, "code": "ego_timeout", "error": f"Ego Lite did not answer within {timeout_seconds}s"}
    except OSError as error:
        printed, failure = "", {"ok": False, "code": "ego_failed", "error": str(error)[:300]}
    space = _marked(printed, SPACE_MARK)
    result = _marked(printed, RESULT_MARK)
    return (json.loads(result) if result else failure), (int(space) if space and space.isdigit() else None)


def _finish_space(command: str, space: int) -> bool:
    result, _ = _run_script(command, "close", {"action": "close", "space": space}, CLEANUP_TIMEOUT_SECONDS)
    return bool(result.get("ok")) or result.get("code") == "ego_space_gone"


def close_session_spaces() -> int:
    """Session end: finish the task spaces this session opened > number finished"""
    command, session, closed = ego_engine.find_ego_browser_command(), session_identity(), 0
    for key, entry in _read_state().items():
        if command and key.endswith("|" + session) and entry.get("space") is not None:
            if _finish_space(command, entry["space"]):
                _save_entry(key, None)
                closed += 1
    return closed


def _refusal(args, code: str, error: str, next_step: str) -> int:
    return out({"ok": False, "code": code, "action": args.action, "engine": "ego", "error": error, "next": next_step})


def run(args) -> int:
    used = [name for name in UNSUPPORTED_OPTIONS if getattr(args, name, None)]
    if used:
        flags = ", ".join("--" + name.replace("_", "-") for name in used)
        return _refusal(args, "engine_unsupported", f"Not available with --engine ego: {flags}",
                        "Run it again without them, or without --engine ego")
    command = ego_engine.find_ego_browser_command()
    if not command:
        return _refusal(args, "ego_unavailable", "Ego Lite is not installed (ego-browser command not found)",
                        "Run it again without --engine ego")
    root = project_root(args)
    session = session_identity()
    key = f"{root}|{session}"
    entry = _read_state().get(key) or {}
    if args.action == "close":
        if entry.get("space") is not None and not _finish_space(command, entry["space"]):
            return _refusal(args, "ego_failed", "The Ego task space was not closed",
                            "Close it in the Ego Lite window")
        _save_entry(key, None)
        return out({"action": "close", "engine": "ego", "summary": "Closed the Ego task space"})

    # Without a session id one confirmation would cover every unrelated caller, so it is asked each time
    is_confirmed = bool(args.confirm_own_logins) or (bool(entry.get("confirmed")) and session != ANONYMOUS_SESSION)
    if not is_confirmed:
        return _refusal(args, "own_logins_unconfirmed", f"Not run: {ASK_USER_TEXT}",
                        f"Ask the user: {ASK_USER_TEXT}. Only after a yes, run it again with --confirm-own-logins")
    is_navigation = args.action in ("open", "goto")
    if is_navigation and not args.url:
        return _refusal(args, "url_required", "--url is required", f"web {args.action} --engine ego --url <url>")
    if args.action == "download" and not args.selector:
        return _refusal(args, "target_required", "--selector is required (CSS or text=Label)",
                        "web download --engine ego --selector 'text=Export' --confirm-mutating")
    if args.action != "open" and entry.get("space") is None:
        return _refusal(args, "browser_not_open", "No Ego task space is open for this repo and session",
                        "web open --engine ego --url <url>")

    if args.action == "open":
        entry["readonly"] = bool(args.readonly)
    entry["confirmed"] = True
    timeout = getattr(args, "timeout", None) or 30
    values = {"action": args.action, "space": entry.get("space"), "spaceName": f"projectops {root.name} {session[:8]}",
              "url": getattr(args, "url", None), "selector": getattr(args, "selector", None), "timeoutMs": timeout * 1000}

    def step(script: str, **extra) -> dict:
        result, space = _run_script(command, script, {**values, **extra}, timeout + SCRIPT_MARGIN_SECONDS)
        if space is not None:
            entry["space"] = values["space"] = space
        return result

    if args.action == "download":
        result, payload = _download(args, root, step)
    else:
        result = step("navigate" if is_navigation else "text")
        payload = None

    if not result.get("ok"):
        # A crashed or hung script can leave the space half-driven: finish it and start over next time
        if result.get("code") in ("ego_timeout", "ego_failed"):
            if entry.get("space") is not None:
                result["space_closed"] = _finish_space(command, entry["space"])
            entry["space"] = None
        elif result.get("code") == "ego_space_gone":
            entry["space"] = None
        _save_entry(key, entry)
        return out({"action": args.action, "engine": "ego", "next": "web open --engine ego --url <url>", **result})
    _save_entry(key, entry)
    payload = payload or (_text_payload(args, result) if args.action == "text" else
                          {"url": result["url"], "title": result["title"], "summary": f"{args.action} done in Ego Lite",
                           "next": "web text --engine ego  # read the screen"})
    if entry.get("readonly"):
        payload["readonly_notice"] = READ_ONLY_NOTICE
        payload["summary"] += f" — {READ_ONLY_NOTICE}"
    return out({"action": args.action, "engine": "ego", "logins": "the person's own (Ego Lite)", **payload})


def _text_payload(args, result: dict) -> dict:
    if result.get("text") is None:
        return {"ok": False, "code": "selector_not_found", "summary": f"No element matches {args.selector}"}
    lines = [line.strip() for line in result["text"].splitlines() if line.strip()]
    match_count = None
    text = "\n".join(lines)
    if args.grep:
        text, match_count = grep_lines(lines, args.grep, max(0, args.around))
    payload = {"text": text[:args.max_chars], "truncated": len(text) > args.max_chars, "chars": len(text),
               "url": result["url"], "title": result["title"], "summary": f"{len(text)} chars"}
    if match_count is not None:
        payload["match_count"] = match_count
    return payload


def _download(args, root: Path, step) -> tuple[dict, dict | None]:
    """(script result, payload). The pressed element is checked first: a mutating-looking one needs --confirm-mutating"""
    found = step("describe")
    if not found.get("ok"):
        return found, None
    target = found.get("target")
    if target is None:
        return {"ok": True}, {"ok": False, "code": "selector_not_found", "summary": f"No element matches {args.selector}"}
    if is_mutating_target(target) and not args.confirm_mutating:
        return {"ok": True}, {"ok": False, "code": "mutating_blocked", "target": target,
                              "summary": f"Did not press '{target.get('text', '')[:40]}' with the person's own logins",
                              "next": "Tell the user what it will change, get approval, then add --confirm-mutating"}
    staging = temp_dir("launch") / "ego-download"
    staging.unlink(missing_ok=True)
    result = step("download", saveAs=str(staging))
    if not result.get("ok"):
        return result, None
    saved = download_path(root, args.out, result["suggested"])
    shutil.move(str(staging), saved)
    return result, {"file": str(saved), "bytes": saved.stat().st_size, "suggested_filename": result["suggested"],
                    "url": result["url"], "summary": f"Downloaded: {saved.name}", "next": "Open the file and check its content"}
