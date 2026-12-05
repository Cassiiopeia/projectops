"""Paseo runtime: the lead starts a separate agent session with the Paseo MCP tools
The account is a Paseo provider (claude-b, ...) that usage-guard maps from the profile alias
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .base import agent_names_in, tool_call

# Same file usage-guard reads to map profiles to Paseo providers: <home>/.paseo/config.json
PASEO_CONFIG_PARTS = (".paseo", "config.json")
TOOL_NAME_PREFIX = "mcp__paseo__"
# usage-guard pick lists a profile's Paseo providers under agents.paseo
PICK_AGENTS_KEY = "paseo"
# create_agent title limit
TITLE_MAX_CHARACTERS = 60


class PaseoRuntime:
    name = "paseo"
    is_separate_session = True

    def detect(self) -> bool:
        return Path.home().joinpath(*PASEO_CONFIG_PARTS).is_file()

    def can_run(self, provider: str) -> bool:
        return True

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """First Paseo provider that runs this profile's account (claude-b), or None"""
        names = agent_names_in(pick_candidate, PICK_AGENTS_KEY)
        return names[0] if names else None

    def model_name_for(self, model: str, settings: dict) -> str:
        """The short name (opus, sonnet), or the id runtimes.paseo.models maps it to (Paseo lists full ids)"""
        models = settings.get("models")
        mapped = models.get(model) if isinstance(models, dict) else None
        return mapped if isinstance(mapped, str) and mapped else model

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict) -> dict:
        # create_agent has no folder or environment: the agent starts in the lead's workspace, and the labels carry the run
        tool_input = {"title": title[:TITLE_MAX_CHARACTERS], "provider": f"{profile}/{model}", "initialPrompt": brief,
                      "labels": dict(env)}
        # A session mode only when the user set one; otherwise Paseo's agent default applies
        mode = settings.get("mode")
        if isinstance(mode, str) and mode:
            tool_input["settings"] = {"modeId": mode}
        return tool_call(f"{TOOL_NAME_PREFIX}create_agent", tool_input,
                         note=f"provider is {profile}/{model}: if Paseo does not accept that model name, "
                              f"resolve the exact id with list_models and use it in provider")

    def send_call(self, agent_id: str, text: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}send_agent_prompt", {"agentId": agent_id, "prompt": text})

    def status_call(self, agent_id: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}get_agent_status", {"agentId": agent_id})

    def stop_call(self, agent_id: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}cancel_agent", {"agentId": agent_id})


RUNTIME = PaseoRuntime()
