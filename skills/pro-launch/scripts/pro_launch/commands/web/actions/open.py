"""`web open` — launch the browser as an independent process and attach over CDP.

Recorded browser verdict (#887): alive and responding > reattach · hung > stop and relaunch · dead > clear leftover locks and relaunch.
What was cleaned up is returned as `recovered`. State lost a browser still running on the profile > adopt it (#1154). Tabs (#878): `--new-tab` · `--tab-name` · `LAUNCH_TAB` give a session its own tab.
A tab named here becomes this session's tab for later commands, and the reply reports the URL that really loaded (#1238).
"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

import browser_pick
import stealth

from pro_launch.commands.web import tabs
from pro_launch.commands.web.navigation_failure import ego_lite_note, goto_failure
from pro_launch.commands.web.recovery import (
    BROWSER_STDERR_FILE, cdp_responds, has_profile_lock, recover_recorded_browser, stderr_tail)
from pro_launch.commands.web.session import (
    bypass_service_workers, close_blank_tabs, read_url_title, settle, web_connect)
from pro_launch.commands.web.watchdog import HUNG_MARK_KEY, set_watched_browser
from pro_launch.registry import Action
from pro_launch.runtime import browser_profiles
from pro_launch.runtime.browser import (
    find_stale_browsers, read_state, require_playwright, running_browser_on_profile, write_state)
from pro_launch.runtime.output import out
from pro_launch.runtime.procs import detach_options, kill_browser, manual_kill_command, pid_alive
from pro_launch.runtime.session_identity import session_identity

# Attempts and interval for waiting on a new browser's CDP port (about 15 seconds)
_PORT_WAIT_SECONDS = 15.0
# Short on both: Windows spends the whole probe timeout on a port nobody listens on yet
_PORT_PROBE_SECONDS = 0.05
_PORT_WAIT_INTERVAL_SECONDS = 0.05


def _pick_tab(ctx, page, state: dict, args):
    """Tab this open will drive > (page, tab name, whether auto-split).
    If no name was given and the chosen tab is in use by another session, do not take it over; open a new tab for this session at the end (#1094)."""
    # Only an explicit name reuses a tab: the tab an earlier open bound to this session must not swallow --new-tab
    name = args.tab_name or tabs.env_tab_name()
    if name:
        existing = tabs.named_tab_page(ctx, state, name)
        if existing is not None:
            tabs.bind_session_tab(state, name)
            return existing, name, False
    if args.new_tab or name:
        name = name or f"tab-{time.strftime('%H%M%S')}"
        page = tabs.new_tab_page(ctx, is_front=args.front)
        tabs.register_tab(state, name, page)
        tabs.bind_session_tab(state, name)
        return page, name, False
    if tabs.is_other_session_tab(page, state):
        return tabs.new_tab_page(ctx, is_front=args.front), None, True
    return page, tabs.session_tab_name(), False


def _session_tab_note(tab_name: str | None) -> tuple[str, str]:
    """(summary part, next part) naming the tab this session now drives. Empty for an unnamed tab."""
    if not tab_name:
        return "", ""
    return (f" — tab '{tab_name}'",
            f"; this session's web commands now drive tab '{tab_name}' ({tabs.TAB_ENV_VAR}={tab_name} from another session)")


def _close_stale_browsers(pid_to_keep) -> list[dict]:
    """Auto-clean abandoned browsers > list of stopped ones (#1027). Skips the browser about to be attached; cleanup failure never blocks open"""
    closed = []
    try:
        for entry in find_stale_browsers()["stale"]:
            if str(entry["pid"]) != str(pid_to_keep) and not kill_browser(int(entry["pid"]), grace=2.0):
                closed.append({"pid": entry["pid"], "profile": entry["profile"], "reasons": entry["reasons"]})
    except Exception:
        return closed
    return closed


def _stale_closed_note(stale_closed: list[dict]) -> str:
    return f" — closed {len(stale_closed)} abandoned browsers" if stale_closed else ""


def _reuse(args, prev: dict, state_f: Path, recovered: list[str], stale_closed: list[dict]) -> int | None:
    """Attach to a running browser. None if attaching hung — the caller stops it and relaunches (#921)"""
    conn, connect_error = web_connect(prev, allow_missing_tab=True)
    if connect_error:
        if connect_error.get("code") == "browser_hung":
            return None
        return out(connect_error)
    pw, _browser, page = conn
    try:
        page, tab_name, is_isolated = _pick_tab(page.context, page, prev, args)
        prev["no_service_workers"] = bool(args.no_service_workers)
        if args.no_service_workers:
            bypass_service_workers(page)
        if args.url:
            page.goto(args.url, wait_until="domcontentloaded", timeout=args.timeout * 1000)
            settle(page, prev, args.timeout)
        url, title = read_url_title(page)
        tab_summary = tabs.tabs_summary(page.context, page, prev, tab_name)
        prev.setdefault("tab_marks", {})[tabs.mark_key(tab_name)] = tabs.tab_mark(page)
        other_sessions = tabs.active_other_sessions(prev)
    except Exception as e:
        failure = goto_failure(e, args.url, prev, page)
        pw.stop()
        return out(failure)
    pw.stop()
    prev["readonly"] = bool(args.readonly)
    prev["last_used"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _merge_reuse_state(state_f, prev)
    warnings = []
    if bool(args.headed) != bool(prev.get("headed")):
        warnings.append("headed only changes on a fresh launch — to change it, run web close, then open again")
    warnings += [setting["warning"] for setting in LAUNCH_ONLY_SETTINGS if not prev.get(setting["state_key"])]
    warn = " / ".join(warnings) or None
    tab_summary_note, tab_next_note = _session_tab_note(tab_name)
    return out({"action": "open", "reused": True, "pid": prev["pid"], "url": url, "title": title,
                "browser": prev.get("browser"), "browser_source": prev.get("browser_source"),
                "readonly": prev["readonly"], "opened_at": prev.get("opened_at"), "warning": warn,
                "tabs": tab_summary, "recovered": recovered, "stale_closed": stale_closed,
                "other_sessions": other_sessions, "isolated_from_other_session": is_isolated,
                "summary": f"Attached to the running browser (since {prev.get('opened_at')}, {tab_summary['count']} tabs)"
                           + tab_summary_note
                           + (" — another session was using that tab, so this session got its own background tab" if is_isolated else "")
                           + _stale_closed_note(stale_closed),
                "next": f"web text  # read the screen text first{tab_next_note}"})


def _merge_reuse_state(state_f: Path, prev: dict) -> None:
    """Write what this open changed onto the fresh file — other sessions' tab records written meanwhile stay (#1154)."""
    fresh = read_state(state_f) if state_f.is_file() else {}
    if str(fresh.get("pid")) != str(prev.get("pid")):
        # Adopted browser or first write: the file has nothing newer for this browser
        write_state(state_f, prev)
        return
    fresh.update(readonly=prev["readonly"], last_used=prev["last_used"],
                 no_service_workers=prev["no_service_workers"])
    for key in ("tabs", "tab_marks", tabs.SESSION_TABS_KEY):
        fresh[key] = {**(fresh.get(key) or {}), **(prev.get(key) or {})}
    write_state(state_f, fresh)


def _adopt_running_browser(prev: dict, profile: Path, root: Path) -> dict | None:
    """State lost its browser but one still runs on this profile > state pointing to it. Else None.

    Launching again would die on the profile lock (browser_start_failed, #1154).
    """
    recorded_pid = prev.get("pid")
    if recorded_pid and pid_alive(int(recorded_pid)):
        return None
    running = running_browser_on_profile(profile)
    if running is None or not cdp_responds(running["cdp"]):
        return None
    adopted = {key: value for key, value in prev.items() if key != HUNG_MARK_KEY}
    adopted.update(running, profile=str(profile), profile_name=browser_profiles.chosen_profile(root))
    adopted.setdefault("opened_at", time.strftime("%Y-%m-%d %H:%M:%S"))
    # Unknown starter: close must not treat it as this session's own
    adopted.setdefault("opened_by_session", "unknown")
    return adopted


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _is_relaunch_exit(exit_code: int | None) -> bool:
    """Windows, elevated caller: the browser relaunches itself without elevation and the started process exits with 0."""
    return sys.platform == "win32" and exit_code == 0


def _wait_for_port(port: int, proc) -> bool:
    deadline = time.monotonic() + _PORT_WAIT_SECONDS
    while time.monotonic() < deadline:
        # Do not wait 15 seconds for a browser that died immediately
        exit_code = proc.poll()
        if exit_code is not None and not _is_relaunch_exit(exit_code):
            return False
        with socket.socket() as probe:
            probe.settimeout(_PORT_PROBE_SECONDS)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(_PORT_WAIT_INTERVAL_SECONDS)
    return False


def _start_failed(proc, profile: Path, stderr_log: Path, recovered: list[str]) -> dict:
    """Pin down the cause — with a leftover process or profile lock, re-downloading the browser does not help (#712)."""
    exit_code = proc.poll()
    proc.terminate()
    locked = has_profile_lock(profile)
    causes = []
    if locked:
        causes.append("The profile lock is still held and another process uses this profile → end that browser, then reopen")
    if exit_code is not None:
        causes.append(f"The browser exited immediately (exit code {exit_code})")
    return {"ok": False, "code": "browser_start_failed", "error": "Browser did not start",
            "causes": causes or None, "profile_locked": locked, "profile": str(profile),
            "recovered": recovered, "stderr_tail": stderr_tail(stderr_log),
            "hint": ("; ".join(causes) if causes else
                     "Read stderr_tail first; if that does not explain it, re-download the browser with web setup")}


# Settings that only apply at browser launch. A browser already running does not pick them up.
# Add one line here and launch args, state record and restart warning all follow
LAUNCH_ONLY_SETTINGS = (
    # window.open after a server response is blocked as null (a flag Playwright launch adds by default)
    {"flag": "--disable-popup-blocking", "state_key": "popup_blocking_off",
     "warning": "This browser was started before popup blocking was turned off — a window opened after a server "
                "response can be blocked. Run web close, then web open again"},
    # While attached, Playwright overrides prefers-color-scheme to light (CDP connect has no option to change it) and reverts on disconnect.
    # On a dark-mode PC the theme flipped twice per command, so sites that reload on theme change (YouTube Studio) reloaded every time (observed).
    # Pinning the browser's real value to light means nothing flips
    {"flag": "--blink-settings=preferredColorScheme=1", "state_key": "light_color_scheme",
     "warning": "This browser was started before the color scheme was pinned — on a dark-mode PC, sites that reload on a theme "
                "change (YouTube Studio) reload at every command. Run web close, then web open again"},
)


def _launch_command(exe: str, port: int, profile: Path, args, use_stealth: bool) -> list[str]:
    cmd = [exe, f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
           f"--window-size={args.width},{args.height}", "--no-first-run", "--no-default-browser-check",
           *(setting["flag"] for setting in LAUNCH_ONLY_SETTINGS)]
    # Google and Apple logins block automated browsers. Launch args also apply to popups opened after disconnect
    if use_stealth:
        cmd += stealth.launch_args(exe)
    if args.ignore_cert_errors:
        cmd.append("--ignore-certificate-errors")
    if not args.headed:
        cmd.append("--headless=new")
    # ⚠️ Passing the destination here finishes the first load **before the hooks are installed**.
    cmd.append("about:blank")
    return cmd


def _web_open(args, root: Path, state_f: Path) -> int:
    sync_playwright, err = require_playwright()
    if err:
        return out({**err, **ego_lite_note()})
    prev = read_state(state_f)
    # Repo profile or the chosen shared profile
    profile = browser_profiles.profile_home(root) / browser_profiles.PROFILE_FOLDER_NAME
    adopted = _adopt_running_browser(prev, profile, root)
    if adopted is not None:
        prev = adopted
        write_state(state_f, prev)
    stale_closed = _close_stale_browsers(prev.get("pid"))
    set_watched_browser(prev.get("pid"))
    decision, recovered = recover_recorded_browser(prev, profile)
    if adopted is not None:
        recovered = ["adopted_running_browser", *recovered]
    # If already running, attach instead of launching. Launching again fails on the profile lock
    if decision == "reuse":
        reused = _reuse(args, prev, state_f, recovered, stale_closed)
        if reused is not None:
            return reused
        # CDP answers but attaching hung — stop it and relaunch with the same profile (login cookies stay in the profile)
        decision, recovered = recover_recorded_browser({**prev, HUNG_MARK_KEY: "connect"}, profile)
    if decision == "blocked":
        pid = prev.get("pid")
        return out({"ok": False, "code": "browser_still_alive", "pid": pid,
                    "error": f"Could not stop the unresponsive browser (pid {pid})",
                    "next": f"{manual_kill_command(pid)}  # end it yourself, then reopen"})

    # ⚠️ Launching via Playwright's launch() makes **the browser die together with the driver.**
    # Calls are split across several runs, so launch the browser outside Playwright as an independent process and attach over CDP.
    # One driver for the whole open: starting it costs most of a second on Windows
    driver = sync_playwright().start()
    bundled = driver.chromium.executable_path
    pick = browser_pick.resolve(bundled)
    # If the env var is wrong, stop instead of falling back to another browser — that is what whoever set it wanted
    if pick.get("error"):
        driver.stop()
        return out({"ok": False, "code": "browser_env_invalid", "error": pick["error"],
                    "next": f"Fix or unset {browser_pick.ENV_VAR}"})
    exe = pick["exe"]
    if not exe:
        driver.stop()
        return out({"ok": False, "code": "browser_missing", "error": "Chromium is not installed",
                    "path": bundled,
                    "next": ("web setup  # downloads the browser (about 100MB). On an internal network, install Chrome or Edge "
                             f"or set {browser_pick.ENV_VAR}=<path to chrome.exe>")})
    profile.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    use_stealth = not args.no_stealth
    stderr_log = browser_profiles.profile_home(root) / BROWSER_STDERR_FILE
    with open(stderr_log, "w", encoding="utf-8") as stderr_file:
        # Must outlive us. Stderr is included as the failure cause
        proc = subprocess.Popen(_launch_command(exe, port, profile, args, use_stealth),
                                stdout=subprocess.DEVNULL, stderr=stderr_file, **detach_options())
    if not _wait_for_port(port, proc):
        driver.stop()
        return out(_start_failed(proc, profile, stderr_log, recovered))
    browser_pid = proc.pid
    if _is_relaunch_exit(proc.poll()):
        relaunched = running_browser_on_profile(profile)
        if relaunched is not None:
            browser_pid = relaunched["pid"]

    # Viewport and override rules carry over — whoever set them never turned them off. Tab records are invalid in a new browser
    cdp = f"http://127.0.0.1:{port}"
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    state = {"cdp": cdp, "pid": browser_pid, "headed": bool(args.headed),
             "stealth": use_stealth, "profile": str(profile), "opened_at": now, **{setting["state_key"]: True for setting in LAUNCH_ONLY_SETTINGS},
             "browser": pick["label"], "browser_source": pick["source"],
             "last_used": now, "readonly": bool(args.readonly),
             # At session end, close only browsers this session launched
             "opened_by_session": session_identity(), "profile_name": browser_profiles.chosen_profile(root),
             "viewport": prev.get("viewport"), "routes": prev.get("routes") or [],
             "no_service_workers": bool(args.no_service_workers)}
    write_state(state_f, state)
    set_watched_browser(browser_pid)

    hooked, tab_summary, name = False, None, None
    loaded_url, loaded_title = None, None
    conn, cerr = web_connect(state, allow_missing_tab=True, driver=driver)
    if cerr and args.url:
        # The browser started but the URL never loaded: an ok reply naming that URL would be false
        return out({**cerr, "action": "open", "url": None, "requested_url": args.url, "pid": browser_pid, "cdp": cdp})
    if not cerr:
        _pw, _br, page = conn
        hooked = True
        try:
            # Clean up blank tabs — stops about:blank tabs left by earlier opens from piling up
            close_blank_tabs(page.context, page)
            name = args.tab_name or tabs.session_tab_name()
            if name:
                # Fresh browser: the first tab takes the name, so --new-tab needs no second tab
                tabs.register_tab(state, name, page)
                tabs.bind_session_tab(state, name)
            if args.url:
                page.goto(args.url, wait_until="domcontentloaded", timeout=args.timeout * 1000)
                settle(page, state, args.timeout)
                loaded_url, loaded_title = read_url_title(page)
            tab_summary = tabs.tabs_summary(page.context, page, state, name)
            state.setdefault("tab_marks", {})[tabs.mark_key(name)] = tabs.tab_mark(page)
        except Exception as e:
            failure = goto_failure(e, args.url, state, page)
            _pw.stop()
            return out(failure)
        _pw.stop()
        write_state(state_f, state)
    tab_summary_note, tab_next_note = _session_tab_note(name)
    return out({"action": "open", "url": loaded_url, "title": loaded_title, "cdp": cdp, "pid": browser_pid,
                "state_file": str(state_f), "console_hook": hooked, **ego_lite_note(),
                "routes": len(state["routes"]), "viewport": state["viewport"],
                "stealth": use_stealth, "readonly": bool(args.readonly), "reused": False,
                "recovered": recovered, "stale_closed": stale_closed, "tabs": tab_summary,
                "browser": pick["label"], "browser_source": pick["source"], "browser_reason": pick["reason"],
                "profile": browser_profiles.chosen_profile(root) or browser_profiles.REPO_PROFILE_NAME,
                "summary": f"Opened the browser ({loaded_url or 'blank tab'})"
                           + tab_summary_note
                           + (" — read-only" if args.readonly else "")
                           + (f" — cleaned up: {', '.join(recovered)}" if recovered else "")
                           + _stale_closed_note(stale_closed),
                "next": "web text  # read the screen text first (web shot only when you need to see the layout)" + tab_next_note})


def configure(p) -> None:
    p.add_argument("--headed", action="store_true",
                   help="open: open a visible window — try this first when social login is blocked (#604)")
    p.add_argument("--no-stealth", action="store_true",
                   help="open: turn off hiding of automation markers (to compare when a site breaks)")
    p.add_argument("--ignore-cert-errors", action="store_true",
                   help="open: ignore self-signed/private certificate errors — for internal test servers; applies to a fresh launch")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=800)
    p.add_argument("--readonly", action="store_true",
                   help="open: read-only session — buttons like delete, release or submit are not pressed without --confirm-mutating")
    p.add_argument("--no-service-workers", dest="no_service_workers", action="store_true",
                   help="open: load pages past service workers — for a site whose service worker never answers")
    p.add_argument("--new-tab", dest="new_tab", action="store_true",
                   help="open: open in a new tab of the running browser — to keep tabs apart from other sessions")
    p.add_argument("--front", action="store_true",
                   help="open: bring a newly created tab to the front (default: new tabs open in the background)")
    p.add_argument("--tab-name", dest="tab_name", default=None,
                   help="open: name this tab. Then LAUNCH_TAB=<name> drives only this tab")
    p.add_argument("--profile", default=None,
                   help="open: shared profile name on this computer — reuses the same login across repos (repo = the repo profile). Remembered per repo")
    p.add_argument("--need", action="append", default=None,
                   help="open: pick the profile marked with this state (kind:name, e.g. login:google) (web profile mark)")


ACTION = Action(name="open", needs="launch", run=_web_open, configure=configure, options=("url", "timeout", "engine"), positional="url",
                help="Launch the browser as a separate process (reattaches if running; cleans up by itself if hung or locked)",
                example="web open --url http://localhost:3000 --headed")
