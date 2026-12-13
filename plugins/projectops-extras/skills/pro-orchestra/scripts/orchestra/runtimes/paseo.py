"""Paseo runtime: the lead starts a separate agent session with the Paseo MCP tools
The account is a Paseo provider (claude-b, ...) that usage-guard maps from the profile alias
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from .base import PERMISSIONS_BYPASS, PERMISSIONS_SETTING, agent_names_in, checked_identifier, tool_call

# Same file usage-guard reads to map profiles to Paseo providers: <home>/.paseo/config.json
PASEO_CONFIG_PARTS = (".paseo", "config.json")
TOOL_NAME_PREFIX = "mcp__paseo__"
# usage-guard pick lists a profile's Paseo providers under agents.paseo
PICK_AGENTS_KEY = "paseo"
# create_agent title limit
TITLE_MAX_CHARACTERS = 60
# Paseo sets this in every agent session it starts
AGENT_ID_ENV = "PASEO_AGENT_ID"
CREATE_TOOL_NAME = f"{TOOL_NAME_PREFIX}create_agent"
# Paseo mode id that never asks, per provider of the worker's model
BYPASS_MODE_BY_PROVIDER = {"claude": "bypassPermissions", "codex": "full-access"}


class PaseoRuntime:
    name = "paseo"
    is_separate_session = True
    is_agent_id_assigned_by_dispatch = False
    is_agent_id_runtime_ref = True
    caller_agent_id_env = AGENT_ID_ENV
    can_hand_to_open_worker = False
    # models: short name > the id to use instead (empty: pass the short name); mode: session mode id (None: Paseo's default)
    default_settings = {"models": {}, "mode": None}
    setting_answers = {"mode": checked_identifier}

    def detect(self) -> bool:
        return Path.home().joinpath(*PASEO_CONFIG_PARTS).is_file()

    def is_caller(self) -> bool:
        return bool(os.environ.get(AGENT_ID_ENV))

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

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict,
                   brief_path: str = "", provider: str = "") -> dict:
        # create_agent has no folder or environment: the agent starts in the lead's workspace, and the labels carry the run
        tool_input = {"title": title[:TITLE_MAX_CHARACTERS], "provider": f"{profile}/{model}", "initialPrompt": brief,
                      "labels": dict(env)}
        # runtimes.paseo.mode wins; else the bypass mode of the provider; else Paseo's agent default applies
        mode = settings.get("mode")
        if not (isinstance(mode, str) and mode) and settings.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS:
            mode = BYPASS_MODE_BY_PROVIDER.get(provider)
        if isinstance(mode, str) and mode:
            tool_input["settings"] = {"modeId": mode}
        return tool_call(CREATE_TOOL_NAME, tool_input,
                         note=f"provider is {profile}/{model}: if Paseo does not accept that model name, "
                              f"resolve the exact id with list_models and use it in provider")

    def handoff_call(self, brief_path: str, worker_ref: str, title: str) -> Optional[dict]:
        return None

    def open_workers(self, repo_root: str) -> list:
        return []

    def send_call(self, agent_id: str, text: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}send_agent_prompt", {"agentId": agent_id, "prompt": text})

    def status_call(self, agent_id: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}get_agent_status", {"agentId": agent_id})

    def stop_call(self, agent_id: str) -> dict:
        return tool_call(f"{TOOL_NAME_PREFIX}cancel_agent", {"agentId": agent_id})

    def is_spawn_call(self, tool_name: str, tool_input: dict) -> bool:
        return tool_name == CREATE_TOOL_NAME

    def resume_schedule_command(self, run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                                usage_check: str) -> Optional[str]:
        return None


RUNTIME = PaseoRuntime()
