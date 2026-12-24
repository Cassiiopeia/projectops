"""Claude Code runtime: the lead starts a background sub-agent of its own session with the Agent tool
The sub-agent shares the lead's account, so the profile and the folder are not passed
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .base import PERMISSIONS_BYPASS, PERMISSIONS_SETTING, tool_call

# Claude Code sets this in every process it starts
DETECTION_ENV_NAME = "CLAUDECODE"
# Claude Code session id of the calling process (any runtime whose agent is a Claude Code session has it)
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
# Provider the Agent tool can run
SUPPORTED_PROVIDER = "claude"
AGENT_TOOL_NAME = "Agent"
AGENT_SUBAGENT_TYPE = "general-purpose"
# The Agent tool's description is a short label
DESCRIPTION_MAX_CHARACTERS = 60


# Enough to hold the last records of a transcript
TRANSCRIPT_TAIL_BYTES = 65536
# How usage-guard's refusal of a prompt is recorded (hooks/usage_guard_hook.py builds the reason)
BLOCKED_PROMPT_PREFIX = "UserPromptSubmit operation blocked by hook:"
USAGE_GUARD_TAG = "[pro-usage-guard]"


def limit_in_transcript(path) -> bool:
    """Nothing was answered since the limit: the last user or assistant record is the API's usage-limit error, or
    usage-guard has refused a prompt after it
    """
    with open(path, "rb") as transcript:
        transcript.seek(0, os.SEEK_END)
        transcript.seek(max(0, transcript.tell() - TRANSCRIPT_TAIL_BYTES))
        lines = transcript.read().decode("utf-8", errors="replace").splitlines()
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if _is_usage_guard_refusal(record):
            return True
        if record.get("type") in ("user", "assistant") and not record.get("isSidechain"):
            return bool(record.get("isApiErrorMessage")) and record.get("error") == "rate_limit"
    return False


def _is_usage_guard_refusal(record: dict) -> bool:
    content = record.get("content")
    return (record.get("type") == "system" and isinstance(content, str) and content.startswith(BLOCKED_PROMPT_PREFIX)
            and USAGE_GUARD_TAG in content)


class ClaudeCodeRuntime:
    name = "claude-code"
    is_separate_session = False
    is_agent_id_assigned_by_dispatch = True
    is_agent_id_runtime_ref = False
    caller_agent_id_env = None
    can_hand_to_open_worker = False
    can_reach_machines = False
    can_start_from_outside = False
    finds_machine_start = False
    default_settings: dict = {}
    setting_answers: dict = {}

    def detect(self) -> bool:
        return bool(os.environ.get(DETECTION_ENV_NAME))

    def is_caller(self) -> bool:
        return bool(os.environ.get(DETECTION_ENV_NAME) or os.environ.get(SESSION_ID_ENV))

    def can_run(self, provider: str) -> bool:
        return provider == SUPPORTED_PROVIDER

    def can_run_unlimited(self, agent: str) -> bool:
        """A sub-agent runs on the lead's own account and model"""
        return False

    def report_bridge(self) -> Optional[str]:
        return None

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """A sub-agent has no account of its own: the alias, when the lead's is known, is only recorded"""
        return profile_alias or ""

    def session_model(self, ref: str) -> Optional[str]:
        return None

    def model_name_for(self, model: str, settings: dict) -> str:
        """The Agent tool takes the short names (opus, sonnet, haiku)"""
        return model

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict,
                   brief_path: str = "", provider: str = "", effort: Optional[str] = None) -> dict:
        # The Agent tool takes no account, folder or environment: the brief carries run id and role
        note = None
        if settings.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS:
            note = ("a sub-agent runs with this session's permission mode: if this session asks for approval, "
                    "start the lead with --dangerously-skip-permissions or use a runtime that opens its own session")
        effort_input = {"effort": effort} if effort else {}
        return tool_call(AGENT_TOOL_NAME, {
            "description": title[:DESCRIPTION_MAX_CHARACTERS], "prompt": brief, "model": model,
            "run_in_background": True, "subagent_type": AGENT_SUBAGENT_TYPE, **effort_input}, note=note)

    def handoff_call(self, brief_path: str, worker_ref: str, title: str) -> Optional[dict]:
        return None

    def open_workers(self, repo_root: str) -> list:
        return []

    def send_call(self, agent_id: str, text: str) -> dict:
        return tool_call("SendMessage", {"to": agent_id, "message": text, "summary": text.splitlines()[0][:80] if text else ""})

    def without_finish_notice(self, call: dict) -> dict:
        # 이 런타임은 전송 시 완료 알림을 예약하지 않는다.
        return call

    def wake_command(self, agent_id: str, text: str) -> Optional[list]:
        """Only its own harness wakes it: nothing outside can message a session"""
        return None

    def status_call(self, agent_id: str) -> dict:
        return tool_call("ListAgents", {}, note=f"alive while {agent_id} is listed; a finished sub-agent reports on its own")

    def stop_call(self, agent_id: str) -> dict:
        return tool_call("TaskStop", {"task_id": agent_id})

    def send_target(self, tool_name: str, tool_input: dict) -> Optional[str]:
        return None

    def live_states(self) -> Optional[dict]:
        return None

    def ended_refs(self) -> Optional[set]:
        return None

    def closed_refs(self) -> Optional[set]:
        return None

    def is_running(self, agent_id: str) -> Optional[bool]:
        return None

    def session_rows(self) -> Optional[dict]:
        return None

    def end_session(self, agent_id: str) -> bool:
        return False

    def is_spawn_call(self, tool_name: str, tool_input: dict) -> bool:
        """An in-process sub-agent is no separate session: the hook records it as a child instead"""
        return False

    def resume_schedule_command(self, run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                                usage_check: str) -> Optional[str]:
        return None


RUNTIME = ClaudeCodeRuntime()
