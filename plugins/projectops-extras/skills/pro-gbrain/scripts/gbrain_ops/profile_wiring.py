"""Every Claude Code profile on this machine (#1286): inventory for doctor, wiring for harness
Hosted brain > copy entry and read hooks from a sibling profile (setup refuses) · local brain > gbrain setup per profile
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import claude_profiles, common, credentials, mcp_check, runtime

PERSONAL_MCP_NAME = "gbrain"
TEAM_MCP_PREFIX = "gbrain-"
# Hooks that read context (what a hosted profile needs); capture hooks write into a local corpus and are not copied
READ_HOOK_EVENTS = {"SessionStart": ("session-start", 5), "UserPromptSubmit": ("user-prompt", 3)}
GBRAIN_HOOK_VERSION = "setup-v1"
HOOK_LAUNCHER = Path(".gbrain") / "hook-launcher" / "gbrain-hook"
CLAUDE_TIMEOUT_SECONDS = 60
HOSTED_CONNECTION_CODE = "setup_hosted_connection"


# ── Inventory ──

def _runner_texts() -> list[str]:
    """Full text of host schedulers that mention gbrain (launchd plists, crontab), to see which folders they ingest"""
    texts = []
    agents = common.home() / "Library" / "LaunchAgents"
    if agents.is_dir():
        for path in sorted(agents.glob("*.plist")):
            text = path.read_text(encoding="utf-8", errors="replace")
            if "gbrain" in text.lower():
                texts.append(text)
    if os.name != "nt" and shutil.which("crontab"):
        try:
            completed = subprocess.run(["crontab", "-l"], capture_output=True, encoding="utf-8", errors="replace", timeout=20)
            texts += [line for line in (completed.stdout or "").splitlines()
                      if "gbrain" in line.lower() and not line.lstrip().startswith("#")]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return texts


def personal_entry(profile: claude_profiles.Profile) -> dict | None:
    """The profile's `gbrain` MCP entry (raw, may hold a token: never print it)"""
    entry = (claude_profiles.mcp_servers(profile) or {}).get(PERSONAL_MCP_NAME)
    return entry if isinstance(entry, dict) else None


def is_hosted(entry: dict | None) -> bool:
    return isinstance(entry, dict) and bool(entry.get("url"))


def inventory(profiles: list[claude_profiles.Profile] | None = None) -> list[dict]:
    """Per profile: personal brain entry, team brain entries, gbrain hooks, transcript ingestion (no secrets)"""
    runner_texts = _runner_texts()
    rows = []
    for profile in profiles or claude_profiles.discover_profiles():
        servers = claude_profiles.mcp_servers(profile)
        hooks = claude_profiles.gbrain_hooks(profile)
        personal = (servers or {}).get(PERSONAL_MCP_NAME)
        transcripts = profile.transcripts_folder
        rows.append({
            "profile": profile.name, "config_dir": str(profile.config_dir),
            "claude_config_dir": profile.env_value or "(unset)",
            "user_config_readable": servers is not None,
            "personal_brain": claude_profiles.describe_entry(personal) if isinstance(personal, dict) else None,
            "team_brains": {name: claude_profiles.describe_entry(entry) for name, entry in sorted((servers or {}).items())
                            if name.startswith(TEAM_MCP_PREFIX) and isinstance(entry, dict)},
            "hook_events": sorted(hooks),
            "missing_read_hooks": [event for event in READ_HOOK_EVENTS if event not in hooks],
            "transcripts_ingested": (any(str(transcripts) in text for text in runner_texts)
                                     if transcripts.is_dir() else None),
        })
    return rows


def next_steps(rows: list[dict]) -> list[dict]:
    """What to run so every profile reads the same brains (one line per gap kind)"""
    steps = []
    missing_wiring = [row["profile"] for row in rows if not row["personal_brain"] or row["missing_read_hooks"]]
    if missing_wiring:
        steps.append({"step": "profiles", "command": "manage harness --harness claude-code --all-profiles",
                      "why": f"profiles without the personal brain entry or its read hooks: {', '.join(missing_wiring)}"})
    team_names = sorted({name for row in rows for name in row["team_brains"]})
    for name in team_names:
        lacking = [row["profile"] for row in rows if name not in row["team_brains"]]
        if lacking:
            steps.append({"step": "team_profiles", "command": "brain_cli.py connect --team --all-profiles --repo <repo>",
                          "why": f"{name} is missing in: {', '.join(lacking)} (run it from the repo that uses {name})"})
    not_ingested = [row for row in rows if row["transcripts_ingested"] is False]
    if not_ingested:
        folders = " ; ".join(f"gbrain transcripts ingest {Path(row['config_dir']) / claude_profiles.TRANSCRIPTS_FOLDER} "
                             "--format claude-code" for row in not_ingested)
        steps.append({"step": "transcripts", "command": folders,
                      "why": "no scheduler ingests these profiles' transcripts: "
                             f"{', '.join(row['profile'] for row in not_ingested)} (run on demand or schedule it like the existing job)"})
    return steps


def check_hosted_entry(entry: dict) -> dict:
    """MCP initialize with the entry's own header: tells a working hosted brain from a broken one (no health document needed)"""
    header = ""
    for key, value in (entry.get("headers") or {}).items():
        if key.lower() == "authorization":
            header = str(value)
    token = header[len("Bearer "):] if header.startswith("Bearer ") else ""
    if not token:
        return {"reachable": None, "detail": "the entry has no Bearer header; cannot check without a token"}
    status, body = mcp_check.McpSession(str(entry["url"]), token).call(
        "initialize", {"protocolVersion": mcp_check.PROTOCOL_VERSION, "capabilities": {},
                       "clientInfo": {"name": mcp_check.USER_AGENT, "version": "1"}})
    return {"reachable": status == 200 and "result" in body, "status": status}


# ── Wiring ──

def _hook_donor_groups(profiles: list[claude_profiles.Profile]) -> dict:
    """Read-context hook groups written by gbrain setup in any profile of this machine, by event"""
    donors = {}
    for profile in profiles:
        for event, groups in claude_profiles.gbrain_hooks(profile).items():
            if event in READ_HOOK_EVENTS and event not in donors:
                marked = [group for group in groups
                          if any(isinstance(hook, dict) and claude_profiles.GBRAIN_HOOK_MARKER in hook for hook in group.get("hooks") or [])]
                if marked:
                    donors[event] = marked[0]
    return donors


def _built_hook_group(event: str) -> dict | None:
    """Same group gbrain setup writes, from the machine's hook launcher (None when gbrain or the launcher is missing)"""
    launcher = common.home() / HOOK_LAUNCHER
    binary = runtime.executable()
    if not (launcher.is_file() and binary):
        return None
    hook_name, timeout_seconds = READ_HOOK_EVENTS[event]
    return {"hooks": [{"type": "command", "command": f"env {launcher} {binary} hook {hook_name}",
                       "timeout": timeout_seconds, claude_profiles.GBRAIN_HOOK_MARKER: GBRAIN_HOOK_VERSION}]}


def plan_hosted(profile: claude_profiles.Profile, profiles: list[claude_profiles.Profile]) -> dict:
    """Hosted path for one profile: copy the personal entry (if missing) and add the missing read hooks"""
    servers = claude_profiles.mcp_servers(profile)
    if servers is None and profile.user_config_file.exists():
        return {"profile": profile.name, "code": "user_config_unreadable", "actions": [],
                "summary": f"{profile.user_config_file} is not readable JSON; not touched"}
    actions = []
    if not is_hosted(personal_entry(profile)):
        source = next((other for other in profiles if other != profile and is_hosted(personal_entry(other))), None)
        if source is None:
            return {"profile": profile.name, "code": "no_hosted_entry", "actions": [],
                    "summary": "no profile on this machine has a hosted gbrain entry to copy"}
        actions.append({"action": "copy_mcp_entry", "from": source.name, "name": PERSONAL_MCP_NAME})
    existing_events = set(claude_profiles.gbrain_hooks(profile))
    donors = _hook_donor_groups(profiles)
    for event in READ_HOOK_EVENTS:
        if event in existing_events:
            continue
        group = donors.get(event) or _built_hook_group(event)
        actions.append({"action": "add_hook", "event": event, "available": group is not None})
    unavailable = [action["event"] for action in actions if action.get("available") is False]
    code = "up_to_date" if not actions else ("hooks_unavailable" if unavailable else "plan")
    summary = {"up_to_date": "hosted entry and read hooks already present",
               "plan": "; ".join(action["action"] + (f" {action.get('event')}" if action.get("event") else "") for action in actions),
               "hooks_unavailable": f"no gbrain hook to copy for {', '.join(unavailable)}: run gbrain setup in a profile "
                                    "with a local brain once, or install gbrain (hook launcher missing)"}[code]
    return {"profile": profile.name, "config_dir": str(profile.config_dir), "path": "hosted", "code": code,
            "actions": actions, "summary": summary}


def _copy_mcp_entry(profile: claude_profiles.Profile, source_name: str, profiles: list) -> dict:
    """claude mcp add-json in the target profile; the entry (with its token) goes to that process only"""
    source = next(other for other in profiles if other.name == source_name)
    entry = personal_entry(source)
    binary = shutil.which("claude")
    if not binary:
        return {"ok": False, "step": "copy_mcp_entry", "detail": "the claude CLI is not on PATH"}
    secrets = [str(value) for value in (entry.get("headers") or {}).values()]
    try:
        completed = subprocess.run([binary, "mcp", "add-json", "--scope", "user", PERSONAL_MCP_NAME, json.dumps(entry)],
                                   capture_output=True, encoding="utf-8", errors="replace", timeout=CLAUDE_TIMEOUT_SECONDS,
                                   stdin=subprocess.DEVNULL, env=claude_profiles.profile_environment(profile, os.environ))
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"ok": False, "step": "copy_mcp_entry", "detail": credentials.mask_values(str(error), secrets)}
    output = credentials.mask_values(((completed.stdout or "") + (completed.stderr or "")).strip()[-400:], secrets)
    return {"ok": completed.returncode == 0, "step": "copy_mcp_entry", "from": source_name, "detail": output}


def _add_hooks(profile: claude_profiles.Profile, events: list[str], profiles: list) -> dict:
    """Back up settings.json > add one gbrain group per missing event (other hooks and keys untouched) > write"""
    path = profile.settings_file
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {"ok": False, "step": "add_hooks", "detail": f"{path} is not valid JSON; not touched"}
    donors = _hook_donor_groups(profiles)
    hooks = data.setdefault("hooks", {})
    added = []
    for event in events:
        group = donors.get(event) or _built_hook_group(event)
        if group is not None:
            hooks.setdefault(event, []).append(group)
            added.append(event)
    if not added:
        return {"ok": False, "step": "add_hooks", "detail": "no hook group available"}
    backup = None
    if path.is_file():
        backup = path.with_name(f"{path.name}.bak-pro-gbrain-{time.strftime('%Y%m%d%H%M%S')}")
        shutil.copy2(path, backup)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "step": "add_hooks", "events": added, "backup": str(backup) if backup else None}


def apply_hosted(plan: dict, profile: claude_profiles.Profile, profiles: list) -> dict:
    steps = []
    for action in plan["actions"]:
        if action["action"] == "copy_mcp_entry":
            steps.append(_copy_mcp_entry(profile, action["from"], profiles))
            if not steps[-1]["ok"]:
                break
    hook_events = [action["event"] for action in plan["actions"] if action["action"] == "add_hook" and action["available"]]
    if hook_events and all(step["ok"] for step in steps):
        steps.append(_add_hooks(profile, hook_events, profiles))
    is_ok = bool(steps) and all(step["ok"] for step in steps)
    return {**plan, "ok": is_ok, "code": "wired" if is_ok else "wiring_failed", "steps": steps,
            "summary": "; ".join(f"{step['step']} {'ok' if step['ok'] else 'failed'}" for step in steps)}


def harness_profiles(args, run_setup) -> dict:
    """manage harness for several profiles: hosted path or gbrain setup per profile; run_setup(args, env) > result"""
    # Consent before any profile is touched (a failure halfway would leave profiles wired differently)
    if args.apply and not args.yes:
        raise common.StepError("needs_consent", "applying this plan requires --yes", "repeat with --apply --yes")
    profiles = claude_profiles.discover_profiles(args.config_dir)
    is_machine_hosted = any(is_hosted(personal_entry(profile)) for profile in profiles)
    results = []
    for profile in profiles:
        if args.harness == "claude-code" and is_machine_hosted:
            # A profile without the entry would get a second, local brain from setup: copy the hosted one instead
            plan = plan_hosted(profile, profiles)
            if args.apply and args.yes and plan["code"] == "plan":
                plan = apply_hosted(plan, profile, profiles)
            results.append(plan)
            continue
        env, _ = runtime.environment(args)
        outcome = run_setup(args, claude_profiles.profile_environment(profile, env))
        results.append({"profile": profile.name, "config_dir": str(profile.config_dir), "path": "setup", **outcome})
    failed = [result["profile"] for result in results if result.get("ok") is False
              or result["code"] in ("wiring_failed", "hooks_unavailable", "no_hosted_entry", "user_config_unreadable")]
    pending = [result["profile"] for result in results if result["code"] == "plan"]
    return {"ok": not failed, "code": "profiles" if not failed else "profiles_partial", "profiles": results,
            "summary": ", ".join(f"{result['profile']}: {result['code']}" for result in results),
            "next": ("repeat with --apply --yes, then restart each changed agent session" if pending and not args.apply
                     else "restart each changed agent session; manage doctor shows every profile")}
