"""PreToolUse hook (Agent, Paseo create_agent, Bash): pro-orchestra lineage and the worker depth rule
Silent unless the project has a current run and the calling session is bound in its roster (any failure is silent too)
Then: create_agent from a worker is denied; Agent from a worker and background Bash are recorded as its children
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

HOOKS_FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_FOLDER))

AGENT_TOOL = "Agent"
PASEO_CREATE_TOOL = "mcp__paseo__create_agent"
BASH_TOOL = "Bash"
HANDLED_TOOLS = (AGENT_TOOL, PASEO_CREATE_TOOL, BASH_TOOL)
# Same names as orchestra.store: the first check runs before the package is imported
SKILL_FOLDER_NAME = "orchestra"
CURRENT_FILE_NAME = "current.json"
# Role of the agent that may open agent sessions (orchestra.defaults.LEAD_ROLE_NAME)
LEAD_ROLE_NAME = "lead"
# Seconds to wait for the roster lock: the hook budget is 5 seconds, and a busy roster is skipped, not waited for
LOCK_TIMEOUT_SECONDS = 1
# Longest label of a registered child (the start of the Agent description or of the background command)
LABEL_MAX_CHARACTERS = 120
SKILL_SCRIPTS_FOLDER = ("skills", "pro-orchestra", "scripts")
SKILL_PACKAGE_NAME = "orchestra"
TOOL_COPY_FOLDER_NAME = "pro-orchestra"


def main(stdin_text: str) -> int:
    try:
        response = build_response(json.loads(stdin_text or "{}"))
    except Exception:  # noqa: BLE001 - a hook bug must not block the user's work
        return 0
    if response:
        print(json.dumps(response))
    return 0


def build_response(payload: dict) -> dict | None:
    """One hook input > deny answer, or None (nothing to say; a child may have been registered on the way)"""
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    session_id = str(payload.get("session_id") or "").strip()
    # Cheap exits first: this runs on every Bash call
    if tool_name not in HANDLED_TOOLS or not session_id:
        return None
    if tool_name == BASH_TOOL and tool_input.get("run_in_background") is not True:
        return None
    if not has_any_current_run():
        return None
    scripts = find_skill_scripts()
    if scripts is None:
        return None
    sys.path.insert(0, str(scripts))
    from orchestra import project, roster, store  # noqa: E402 - path set above

    # Current run of this project > calling agent
    project_info = project.detect(Path(str(payload.get("cwd") or os.getcwd())))
    run_id = store.current_run_id(project_info.key)
    if run_id is None:
        return None
    run = store.run_dir(project_info.key, run_id)
    caller = roster.resolve_session(run, session_id, LOCK_TIMEOUT_SECONDS)
    if caller is None:
        return None
    # A sub-agent's call carries its parent's session id: agent_id / agent_type, when the input has them, mark it as made
    # inside a sub-agent; without them a sub-agent is indistinguishable from its session's agent (the lead's own workers too)
    subagent_id = text_field(payload, "agent_id")
    is_worker = caller.role != LEAD_ROLE_NAME or bool(subagent_id or text_field(payload, "agent_type"))
    if tool_name == PASEO_CREATE_TOOL:
        return deny_worker_session(project_info) if is_worker else None
    # The lead's own Agent workers are recorded by dispatch and their claim; only a worker's sub-agents are new
    if tool_name == AGENT_TOOL and not is_worker:
        return None
    # Recorded before the call runs: a call denied later by another hook leaves a child that never started (accepted)
    record_child_in_roster(run, caller.agent_id, subagent_id, payload, tool_input)
    return None


def deny_worker_session(project_info) -> dict | None:
    """Deny unless allow_worker_sessions is on: a worker's agent sessions come from the lead"""
    from orchestra import config

    if config.load(project_info).get("allow_worker_sessions") is True:
        return None
    return deny("workers do not open agent sessions: ask the lead to start one (orchestra_cli.py dispatch), "
                "or use the in-process Agent tool")


def record_child_in_roster(run: Path, session_agent_id: str, subagent_id: str, payload: dict, tool_input: dict) -> None:
    """Sub-agent (Agent tool) or job (background Bash) under the calling agent; the id comes from the tool call
    No lease: nothing renews it, so the reaper never asks about it; it ends when its parent does
    The caller is the orchestra agent whose runtime_ref is subagent_id when there is one, else the session's agent
    """
    from orchestra import roster
    from orchestra.runtimes import claude_code

    matched = roster.agent_by_runtime_ref(run, subagent_id, LOCK_TIMEOUT_SECONDS) if subagent_id else None
    parent_agent_id = matched.agent_id if matched else session_agent_id
    call_id = str(payload.get("tool_use_id") or "").strip() or uuid.uuid4().hex[:12]
    if payload.get("tool_name") == AGENT_TOOL:
        child = {"id": f"subagent-{call_id}", "kind": roster.KIND_SUBAGENT, "runtime": claude_code.RUNTIME.name,
                 "label": one_line_label(tool_input.get("description") or tool_input.get("prompt"))}
    else:
        child = {"id": f"job-{call_id}", "kind": roster.KIND_JOB, "label": one_line_label(tool_input.get("command"))}
    roster.register_child(run, parent_agent_id, child, LOCK_TIMEOUT_SECONDS)


def text_field(payload: dict, key: str) -> str:
    """A payload field as trimmed text; empty when it is missing or not text (the input is not trusted to be well formed)"""
    value = payload.get(key)
    return value.strip() if isinstance(value, str) else ""


def one_line_label(value) -> str | None:
    """Line breaks and runs of spaces collapsed, first LABEL_MAX_CHARACTERS characters; None when empty"""
    text = " ".join(str(value or "").split())[:LABEL_MAX_CHARACTERS]
    return text or None


def has_any_current_run() -> bool:
    """Some project under work/orchestra has a current.json (os only: no package import, no git)"""
    from projectops_paths import work_dir

    try:
        with os.scandir(work_dir(SKILL_FOLDER_NAME, should_migrate=False)) as entries:
            return any(os.path.isfile(os.path.join(entry.path, CURRENT_FILE_NAME)) for entry in entries)
    except OSError:
        return False


def find_skill_scripts() -> Path | None:
    """Skill scripts folder: plugin layout (hooks/../skills/...), then the local tool copy"""
    from projectops_paths import projectops_home

    candidates = (HOOKS_FOLDER.parent.joinpath(*SKILL_SCRIPTS_FOLDER),
                  projectops_home() / "tools" / TOOL_COPY_FOLDER_NAME / "scripts")
    return next((candidate for candidate in candidates if (candidate / SKILL_PACKAGE_NAME).is_dir()), None)


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": f"[pro-orchestra] {reason}"}}


def read_stdin_text() -> str:
    """Hook input as UTF-8 whatever the console code page is (Windows)"""
    try:
        return sys.stdin.buffer.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""


if __name__ == "__main__":
    sys.exit(main(read_stdin_text()))
