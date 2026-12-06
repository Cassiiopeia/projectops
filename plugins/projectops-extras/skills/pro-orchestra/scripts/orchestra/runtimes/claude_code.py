"""Claude Code runtime: the lead starts a background sub-agent of its own session with the Agent tool
The sub-agent shares the lead's account, so the profile and the folder are not passed
"""
from __future__ import annotations

import os
from typing import Optional

from ..caller_identity import CLAUDE_CODE_ENV
from .base import tool_call

# Claude Code sets this in every process it starts
DETECTION_ENV_NAME = CLAUDE_CODE_ENV
# Provider the Agent tool can run
SUPPORTED_PROVIDER = "claude"
AGENT_TOOL_NAME = "Agent"
AGENT_SUBAGENT_TYPE = "general-purpose"
# The Agent tool's description is a short label
DESCRIPTION_MAX_CHARACTERS = 60


class ClaudeCodeRuntime:
    name = "claude-code"
    is_separate_session = False

    def detect(self) -> bool:
        return bool(os.environ.get(DETECTION_ENV_NAME))

    def can_run(self, provider: str) -> bool:
        return provider == SUPPORTED_PROVIDER

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """A sub-agent has no account of its own: the alias, when the lead's is known, is only recorded"""
        return profile_alias or ""

    def model_name_for(self, model: str, settings: dict) -> str:
        """The Agent tool takes the short names (opus, sonnet, haiku)"""
        return model

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict) -> dict:
        # The Agent tool takes no account, folder or environment: the brief carries run id and role
        return tool_call(AGENT_TOOL_NAME, {
            "description": title[:DESCRIPTION_MAX_CHARACTERS], "prompt": brief, "model": model,
            "run_in_background": True, "subagent_type": AGENT_SUBAGENT_TYPE})

    def send_call(self, agent_id: str, text: str) -> dict:
        return tool_call("SendMessage", {"to": agent_id, "message": text, "summary": text.splitlines()[0][:80] if text else ""})

    def status_call(self, agent_id: str) -> dict:
        return tool_call("ListAgents", {}, note=f"alive while {agent_id} is listed; a finished sub-agent reports on its own")

    def stop_call(self, agent_id: str) -> dict:
        return tool_call("TaskStop", {"task_id": agent_id})


RUNTIME = ClaudeCodeRuntime()
