"""PreToolUse (every tool) + UserPromptSubmit guard, off unless config.json usage-guard.enforce_hook is true
New work (Agent, create_agent): stop > deny | send_agent_prompt: send-loop limit only | other tools: this session stopped > deny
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
CONFIG_KEY_ENFORCE_PROMPT = "enforce_prompt_hook"
# A running tool call never blocks on an unanswered check, so it does not wait long
RUNNING_TURN_BUDGET_SECONDS = 3
PROFILE_NOT_FOUND = "profile not found"
UNLOCK_COMMAND = "python3 ~/.projectops/bin/projectops_cli.py usage-guard rules options --enforce-hook off"
AGENT_TOOL = "Agent"
PASEO_CREATE_TOOL = "mcp__paseo__create_agent"
PASEO_SEND_TOOL = "mcp__paseo__send_agent_prompt"
NEW_WORK_TOOLS = (AGENT_TOOL, PASEO_CREATE_TOOL)
USER_PROMPT_EVENT = "UserPromptSubmit"
MODEL_BLOCK_KINDS = ("model_only", "model_deny")
# Send loop: at most this many messages from one session to one agent inside the window
SEND_LIMIT_PER_WINDOW = 6
SEND_WINDOW_SECONDS = 600
# Running-turn check: a "not stopped" answer is reused this long per session (usage readings renew every 2-10 min)
RUNNING_TURN_CACHE_SECONDS = 30
RUNNING_TURN_CACHE_FOLDER_NAME = "running-turn"
SKILL_NAME = "usage-guard"
SEND_LOG_FOLDER_NAME = "paseo-sends"
REMOTE_NOTICE_FOLDER_NAME = "remote-notices"
# Paseo keeps this computer's server id in this file of its home folder
PASEO_SERVER_ID_FILE_NAME = "server-id"
# Skill scripts: plugin layout (hooks/../skills/...), then the local tool copy
SCRIPTS_CANDIDATES = (Path(__file__).resolve().parent.parent / "skills" / "pro-usage-guard" / "scripts",
                      Path(__file__).resolve().parent.parent / "scripts",
                      projectops_home() / "tools" / "pro-usage-guard" / "scripts")


def main(stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text or "{}")
        event_name = payload.get("hook_event_name")
        if event_name == USER_PROMPT_EVENT:
            if not (is_enforced() and is_prompt_enforced()):
                return 0
            response = handle_user_prompt(payload)
        else:
            tool_name = payload.get("tool_name")
            if not tool_name or not is_enforced():
                return 0
            if tool_name in NEW_WORK_TOOLS and is_for_other_computer(payload):
                response = unknown_limit_notice(payload)
            elif tool_name in NEW_WORK_TOOLS:
                response = build_response(payload)
            elif tool_name == PASEO_SEND_TOOL:
                response = check_send_loop(payload)
            else:
                response = check_running_turn(payload)
    except Exception:  # noqa: BLE001 - a hook bug must not block the user's work
        return 0
    if response:
        print(json.dumps(response))
    return 0


def _config_section() -> dict:
    try:
        section = json.loads(CONFIG_PATH.read_text(encoding="utf-8")).get(CONFIG_SECTION)
    except (OSError, ValueError, AttributeError):
        return {}
    return section if isinstance(section, dict) else {}


def is_enforced() -> bool:
    return _config_section().get(CONFIG_KEY_ENFORCE) is True


def is_prompt_enforced() -> bool:
    return _config_section().get(CONFIG_KEY_ENFORCE_PROMPT) is True


def extract_model(payload: dict) -> str | None:
    """Read model hint from PreToolUse tool_input or UserPromptSubmit payload, None when absent"""
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict):
        for key in ("model", "model_id"):
            value = str(tool_input.get(key) or "").strip()
            if value:
                return value
    value = str(payload.get("model") or "").strip()
    return value or None
def target_agent_name(payload: dict) -> str | None:
    """Paseo provider of the agent about to be created ("claude-b"), None when unknown"""
    if payload.get("tool_name") != PASEO_CREATE_TOOL:
        return None
    tool_input = payload.get("tool_input") or {}
    provider = str(tool_input.get("provider") or "").split("/", 1)[0].strip()
    return provider or None


def is_for_other_computer(payload: dict) -> bool:
    """A Paseo call for another server: its sign-ins are its own. Without this computer's id the call counts as local"""
    server_id = str((payload.get("tool_input") or {}).get("serverId") or "").strip()
    if not server_id:
        return False
    home = Path(os.environ.get("PASEO_HOME") or Path.home() / ".paseo").expanduser()
    try:
        own_id = (home / PASEO_SERVER_ID_FILE_NAME).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return bool(own_id) and server_id != own_id


def unknown_limit_notice(payload: dict) -> dict | None:
    """Say once per session and server that the limit there is not known. No permission decision"""
    server_id = str(payload["tool_input"]["serverId"]).strip()
    digest = hashlib.sha256(f"{payload.get('session_id') or ''}\n{server_id}".encode("utf-8")).hexdigest()[:32]
    marker = temp_dir(SKILL_NAME) / REMOTE_NOTICE_FOLDER_NAME / digest
    if marker.exists():
        return None
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "additionalContext": "[pro-usage-guard] This agent starts on another computer: the usage limit there is not "
                             "known and was not checked."}}


def check_send_loop(payload: dict, now: float | None = None) -> dict | None:
    """Count this send > deny when the window is already full; denied sends are not counted, so the window drains"""
    agent_id = str((payload.get("tool_input") or {}).get("agentId") or "").strip()
    if not agent_id:
        return None
    # 같은 호출을 두 hook(플러그인 + 남은 수동 등록)이 받으면 한 번만 셈
    if is_already_counted(str(payload.get("tool_use_id") or "")):
        return None
    now = time.time() if now is None else now
    # A stop order the orchestra CLI returned passes once, so a full window cannot keep a worker running
    if is_stop_order(agent_id, str((payload.get("tool_input") or {}).get("prompt") or "")):
        return None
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


def is_stop_order(agent_id: str, prompt: str) -> bool:
    """Consumes the pass pro-orchestra granted for this exact send; False without pro-orchestra"""
    scripts = str(Path(__file__).resolve().parent.parent / "skills" / "pro-orchestra" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    try:
        from orchestra import stop_passes  # noqa: E402 - path set above
    except ImportError:
        return False
    return stop_passes.consume(agent_id, prompt)


def is_already_counted(tool_use_id: str) -> bool:
    """First hook to create the marker counts the send; hooks run side by side, so the create is exclusive"""
    if not tool_use_id:
        return False
    digest = hashlib.sha256(tool_use_id.encode("utf-8")).hexdigest()[:32]
    marker = temp_dir(SKILL_NAME) / SEND_LOG_FOLDER_NAME / "counted" / digest
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return True
    return False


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


def _run_check(payload: dict, budget_seconds: int | None = None) -> tuple[dict | None, dict, str | None]:
    """Return (check_result_or_None, config_section, error_label); no budget = the check_timeout_seconds setting"""
    scripts = next((candidate for candidate in SCRIPTS_CANDIDATES if (candidate / "usage_guard").is_dir()), None)
    if scripts is None:
        return None, {}, None
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    from usage_guard import config  # noqa: E402 - path set above
    section = config.load_section()
    outcome: dict = {}
    worker = threading.Thread(target=_check, args=(payload, outcome), daemon=True)
    worker.start()
    worker.join(budget_seconds or config.check_timeout_seconds(section))
    return outcome.get("result"), section, outcome.get("error")


def _is_model_block(result: dict) -> bool:
    if result.get("reason") in MODEL_BLOCK_KINDS:
        return True
    return any(item.get("kind") in MODEL_BLOCK_KINDS for item in result.get("blocking") or [])


def build_response(payload: dict) -> dict | None:
    result, section, error = _run_check(payload)
    if result is None and not section and error is None:
        return None
    if result is None:
        reason = unanswered_reason(section, error)
        return deny(reason) if reason else None
    if result.get("action") == "go":
        return None
    reason = stop_reason(result)
    target = result.get("agent") or result.get("profile")
    return deny(reason + f" Do not dispatch new work to this profile; use another profile, or run "
                         f"`usage_cli.py wait --profile {result.get('profile')}` in the background ({target}).")


def unanswered_reason(section: dict, error: str | None) -> str | None:
    """Check gave no result > block reason, None to let it pass
    No matching profile follows on_unknown; a timeout or crash is a lookup failure and follows on_lookup_error
    """
    from usage_guard import config  # noqa: E402
    if error == PROFILE_NOT_FOUND:
        setting, action = "on_unknown", config.on_unknown(section)
        cause = "no usage profile matches this session"
    else:
        setting, action = "on_lookup_error", config.on_lookup_error(section)
        cause = (f"the usage check failed ({error})" if error
                 else f"the usage check did not answer within {config.check_timeout_seconds(section)}s")
    if action == "go":
        return None
    return f"[pro-usage-guard] {cause}; {setting} = stop. To lift the guard, run in a terminal: {UNLOCK_COMMAND}"


def stop_reason(result: dict) -> str:
    reason = f"[pro-usage-guard] {result.get('summary')}"
    return reason + (f" free_at: {result['free_at_local']}." if result.get("free_at_local") else "")


def check_running_turn(payload: dict) -> dict | None:
    """Tool call inside a turn > deny only on a definite stop for this session; unreadable usage never blocks here"""
    cache_file = _running_turn_cache_file(payload)
    if _is_recent_go(cache_file):
        return None
    result, _section, _error = _run_check(payload, RUNNING_TURN_BUDGET_SECONDS)
    if result is None or result.get("verdict") != "stop" or result.get("agent"):
        _mark_go(cache_file)
        return None
    reason = stop_reason(result)
    return deny(reason + " This profile is over its usage rule: stop calling tools, end this turn now and write a short "
                         "handoff in text (what is done, what is left). Do not retry, wait or loop.")


def _running_turn_cache_file(payload: dict) -> Path | None:
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return None
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    return temp_dir(SKILL_NAME) / RUNNING_TURN_CACHE_FOLDER_NAME / digest


def _is_recent_go(cache_file: Path | None) -> bool:
    """Same session answered "not stopped" within the cache window > skip the check (~100 ms per tool call)"""
    try:
        return cache_file is not None and time.time() - cache_file.stat().st_mtime < RUNNING_TURN_CACHE_SECONDS
    except OSError:
        return False


def _mark_go(cache_file: Path | None) -> None:
    if cache_file is None:
        return
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.touch()
    except OSError:
        pass


def handle_user_prompt(payload: dict) -> dict | None:
    result, section, error = _run_check(payload)
    if result is None and not section and error is None:
        return None
    from usage_guard import config  # noqa: E402
    if result is None:
        reason = unanswered_reason(section, error)
        return block_prompt(reason) if reason else None
    if result.get("action") == "go":
        return None
    prefix = config.handoff_prefix(section)
    prompt_text = str(payload.get("prompt") or "").lstrip()
    model_blocked = _is_model_block(result)
    if not model_blocked and prompt_text.startswith(prefix):
        return {"hookSpecificOutput": {
            "hookEventName": USER_PROMPT_EVENT,
            "additionalContext": (
                f"[pro-usage-guard] Handoff mode ({prefix}): this profile is blocked by a usage rule. "
                "Summarize current progress for handoff and stop; do not spawn subagents or start new work."
            ),
        }}
    reason = stop_reason(result)
    if not model_blocked:
        reason += f" Start your prompt with `{prefix}` for one wrap-up handoff turn (subagents stay blocked)."
    return block_prompt(reason)


def _check(payload: dict, outcome: dict) -> None:
    try:
        from usage_guard import commands, config, model_rules, profiles
        context = commands.Context(None)
        profile, agent = None, None
        name = target_agent_name(payload)
        if name:
            agent = f"paseo:{name}"
            profile, _via = profiles.find_agent(context.profiles, context.section, agent)
        if profile is None:
            profile = profiles.find_session_profile(context.profiles, current_session_folder())
        if profile is None:
            outcome["error"] = PROFILE_NOT_FOUND
            return
        now = commands.timefmt.utc_now()
        model = extract_model(payload)
        block = model_rules.check_model_access(
            model, profile.alias, profile.ref.default_alias, profile.provider,
            config.model_rules(context.section), now, context.zone)
        if block:
            result = commands.model_block_result(profile, block, context, now, model)
        else:
            result = commands.check_one(profile, commands.fetch_snapshot(profile, context.section), context, now, model)
        outcome["result"] = {**result, "agent": agent}
    except Exception as error:  # noqa: BLE001 - reported as unknown by the caller
        outcome["error"] = type(error).__name__


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def block_prompt(reason: str) -> dict:
    return {"decision": "block", "reason": reason}

if __name__ == "__main__":
    sys.exit(main(sys.stdin.buffer.read().decode("utf-8")))
