"""PreToolUse hook (Agent, Paseo create_agent / send_agent_prompt): deny dispatch when pro-usage-guard answers stop
Off unless config.json usage-guard.enforce_hook is true; target = the Paseo provider of the agent, else this session
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from projectops_paths import config_file, projectops_home  # noqa: E402

# Same override as usage_cli (PRO_USAGE_GUARD_CONFIG) so trials never touch the real file
CONFIG_PATH = Path(os.environ.get("PRO_USAGE_GUARD_CONFIG") or config_file()).expanduser()
CONFIG_SECTION = "usage-guard"
CONFIG_KEY_ENFORCE = "enforce_hook"
FETCH_BUDGET_SECONDS = 3
AGENT_TOOL = "Agent"
PASEO_CREATE_TOOL = "mcp__paseo__create_agent"
PASEO_SEND_TOOL = "mcp__paseo__send_agent_prompt"
GUARDED_TOOLS = (AGENT_TOOL, PASEO_CREATE_TOOL, PASEO_SEND_TOOL)
# Paseo agent records: ~/.paseo/agents/<workspace>/<agentId>.json with "provider"
PASEO_AGENTS_FOLDER = Path.home() / ".paseo" / "agents"
# Skill scripts: plugin layout (hooks/../skills/...), then the local tool copy
SCRIPTS_CANDIDATES = (Path(__file__).resolve().parent.parent / "skills" / "pro-usage-guard" / "scripts",
                      Path(__file__).resolve().parent.parent / "scripts",
                      projectops_home() / "tools" / "pro-usage-guard" / "scripts")


def main(stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text or "{}")
        if payload.get("tool_name") not in GUARDED_TOOLS or not is_enforced():
            return 0
        response = build_response(payload)
    except Exception:  # noqa: BLE001 - a hook bug must not block the user's work
        return 0
    if response:
        print(json.dumps(response, ensure_ascii=False))
    return 0


def is_enforced() -> bool:
    try:
        section = json.loads(CONFIG_PATH.read_text(encoding="utf-8")).get(CONFIG_SECTION)
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(section, dict) and section.get(CONFIG_KEY_ENFORCE) is True


def target_agent_name(payload: dict) -> str | None:
    """Paseo provider of the agent the tool will start or talk to ("claude-b"), None when unknown"""
    tool_input = payload.get("tool_input") or {}
    if payload.get("tool_name") == PASEO_CREATE_TOOL:
        provider = str(tool_input.get("provider") or "").split("/", 1)[0].strip()
        return provider or None
    if payload.get("tool_name") == PASEO_SEND_TOOL:
        agent_id = str(tool_input.get("agentId") or "").strip()
        if not agent_id or "/" in agent_id or ".." in agent_id:
            return None
        for record in PASEO_AGENTS_FOLDER.glob(f"*/{agent_id}.json"):
            try:
                provider = json.loads(record.read_text(encoding="utf-8")).get("provider")
            except (OSError, ValueError):
                continue
            return str(provider) if provider else None
    return None


def current_session_folder() -> str:
    return os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")


def build_response(payload: dict) -> dict | None:
    scripts = next((candidate for candidate in SCRIPTS_CANDIDATES if (candidate / "usage_guard").is_dir()), None)
    if scripts is None:
        return None
    sys.path.insert(0, str(scripts))
    outcome: dict = {}
    worker = threading.Thread(target=_check, args=(payload, outcome), daemon=True)
    worker.start()
    worker.join(FETCH_BUDGET_SECONDS)
    from usage_guard import config  # noqa: E402 - path set above
    section = config.load_section()
    if "result" not in outcome:
        if config.on_unknown(section) == "go":
            return None
        return deny(f"[pro-usage-guard] usage could not be read within {FETCH_BUDGET_SECONDS}s "
                    f"({outcome.get('error', 'timeout')}); on_unknown = stop. Run usage_cli.py check to see why.")
    result = outcome["result"]
    if result.get("action") == "go":
        return None
    reason = f"[pro-usage-guard] {result.get('summary')}"
    if result.get("free_at_local"):
        reason += f" free_at: {result['free_at_local']}."
    target = result.get("agent") or result.get("profile")
    return deny(reason + f" Do not dispatch new work to this profile; use another profile, or run "
                         f"`usage_cli.py wait --profile {result.get('profile')}` in the background ({target}).")


def _check(payload: dict, outcome: dict) -> None:
    try:
        from usage_guard import commands, profiles
        context = commands.Context(None)
        profile, agent = None, None
        name = target_agent_name(payload)
        if name:
            agent = f"paseo:{name}"
            profile, _via = profiles.find_agent(context.profiles, context.section, agent)
        if profile is None:
            profile = profiles.find(context.profiles, current_session_folder())
        if profile is None:
            outcome["error"] = "profile not found"
            return
        result = commands.check_one(profile, commands.fetch_snapshot(profile), context, commands.timefmt.utc_now())
        outcome["result"] = {**result, "agent": agent}
    except Exception as error:  # noqa: BLE001 - reported as unknown by the caller
        outcome["error"] = type(error).__name__


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


if __name__ == "__main__":
    sys.exit(main(sys.stdin.read()))
