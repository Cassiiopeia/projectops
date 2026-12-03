"""PreToolUse hook (Agent, Paseo create_agent / send_agent_prompt)
New work (Agent, create_agent): denied when pro-usage-guard answers stop; target = the new agent's provider, else this session
Messages to a running agent: never gated by usage; denied only when one session keeps sending to the same agent
Off unless config.json usage-guard.enforce_hook is true
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from projectops_paths import config_file, projectops_home, temp_dir  # noqa: E402

# Same override as usage_cli (PRO_USAGE_GUARD_CONFIG) so trials never touch the real file
CONFIG_PATH = Path(os.environ.get("PRO_USAGE_GUARD_CONFIG") or config_file()).expanduser()
CONFIG_SECTION = "usage-guard"
CONFIG_KEY_ENFORCE = "enforce_hook"
FETCH_BUDGET_SECONDS = 3
AGENT_TOOL = "Agent"
PASEO_CREATE_TOOL = "mcp__paseo__create_agent"
PASEO_SEND_TOOL = "mcp__paseo__send_agent_prompt"
NEW_WORK_TOOLS = (AGENT_TOOL, PASEO_CREATE_TOOL)
GUARDED_TOOLS = (*NEW_WORK_TOOLS, PASEO_SEND_TOOL)
# Send loop: at most this many messages from one session to one agent inside the window
SEND_LIMIT_PER_WINDOW = 6
SEND_WINDOW_SECONDS = 600
SKILL_NAME = "usage-guard"
SEND_LOG_FOLDER_NAME = "paseo-sends"
# Skill scripts: plugin layout (hooks/../skills/...), then the local tool copy
SCRIPTS_CANDIDATES = (Path(__file__).resolve().parent.parent / "skills" / "pro-usage-guard" / "scripts",
                      Path(__file__).resolve().parent.parent / "scripts",
                      projectops_home() / "tools" / "pro-usage-guard" / "scripts")


def main(stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text or "{}")
        tool_name = payload.get("tool_name")
        if tool_name not in GUARDED_TOOLS or not is_enforced():
            return 0
        response = build_response(payload) if tool_name in NEW_WORK_TOOLS else check_send_loop(payload)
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
    """Paseo provider of the agent about to be created ("claude-b"), None when unknown"""
    if payload.get("tool_name") != PASEO_CREATE_TOOL:
        return None
    tool_input = payload.get("tool_input") or {}
    provider = str(tool_input.get("provider") or "").split("/", 1)[0].strip()
    return provider or None


def check_send_loop(payload: dict, now: float | None = None) -> dict | None:
    """Count this send > deny when the window is already full; denied sends are not counted, so the window drains"""
    agent_id = str((payload.get("tool_input") or {}).get("agentId") or "").strip()
    if not agent_id:
        return None
    now = time.time() if now is None else now
    record = send_record_path(str(payload.get("session_id") or ""), agent_id)
    recent = [sent_at for sent_at in read_send_times(record) if now - sent_at < SEND_WINDOW_SECONDS]
    if len(recent) >= SEND_LIMIT_PER_WINDOW:
        wait_seconds = int(SEND_WINDOW_SECONDS - (now - min(recent))) + 1
        return deny(f"[pro-usage-guard] this session already sent {len(recent)} messages to agent {agent_id} in "
                    f"{SEND_WINDOW_SECONDS // 60} minutes: this looks like two agents waking each other. Do not retry "
                    f"or wait in a loop; end your turn, and leave any report in an issue comment or a file. "
                    f"Sending opens again in {wait_seconds}s.")
    write_send_times(record, [*recent, now])
    return None


def send_record_path(session_id: str, agent_id: str) -> Path:
    """One file per sender and receiver, so another session can still send a stop message to a looping agent"""
    digest = hashlib.sha256(f"{session_id}\n{agent_id}".encode("utf-8")).hexdigest()[:32]
    return temp_dir(SKILL_NAME) / SEND_LOG_FOLDER_NAME / f"{digest}.json"


def read_send_times(record: Path) -> list[float]:
    try:
        stored = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in stored if isinstance(item, (int, float))] if isinstance(stored, list) else []


def write_send_times(record: Path, sent_times: list[float]) -> None:
    """Write beside > replace, so a concurrent reader never sees half a file"""
    record.parent.mkdir(parents=True, exist_ok=True)
    draft = record.with_name(f"{record.name}.{os.getpid()}")
    draft.write_text(json.dumps(sent_times), encoding="utf-8")
    os.replace(draft, record)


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
