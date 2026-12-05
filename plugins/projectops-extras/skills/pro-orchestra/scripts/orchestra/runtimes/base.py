"""Runtime adapter contract: how one agent runtime starts, messages, checks and stops a worker
An MCP runtime answers with the tool call for the agent to make; nothing is executed here
"""
from __future__ import annotations

from typing import Optional, Protocol


# Environment (or label) names that carry the run to a worker; the lineage hook reads the same names
SESSION_ENV_RUN = "PROJECTOPS_ORCHESTRA_RUN"
SESSION_ENV_ROLE = "PROJECTOPS_ORCHESTRA_ROLE"
SESSION_ENV_TASK = "PROJECTOPS_ORCHESTRA_TASK"


class Runtime(Protocol):
    """name: id used by --runtime; is_separate_session: the worker outlives the lead's turn (own agent session)"""
    name: str
    is_separate_session: bool

    def detect(self) -> bool:
        """This runtime is usable on this machine"""

    def can_run(self, provider: str) -> bool:
        """The runtime can run models of this provider (claude, codex, ...)"""

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """The runtime's own name for a usage-guard profile, from that profile's pick candidate; None when it has none"""

    def model_name_for(self, model: str, settings: dict) -> str:
        """The model name this runtime's calls take: the short name (opus, sonnet), or the one config maps it to"""

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict) -> dict:
        """Tool call that starts a worker: profile is agent_name_for's answer, model model_name_for's, settings runtimes.<name> of the config"""

    def send_call(self, agent_id: str, text: str) -> dict:
        """Tool call that sends text to a running worker"""

    def status_call(self, agent_id: str) -> dict:
        """Tool call that tells whether the worker is alive"""

    def stop_call(self, agent_id: str) -> dict:
        """Tool call that stops the worker's current run"""


def tool_call(tool: str, tool_input: dict, note: Optional[str] = None) -> dict:
    """{"tool": MCP or built-in tool name, "input": its arguments}, plus an optional note on how to read the answer"""
    call = {"tool": tool, "input": tool_input}
    if note:
        call["note"] = note
    return call


def agent_names_in(pick_candidate: dict, tool_name: str) -> list:
    """Names of one usage-guard pick candidate's agents for a tool (paseo, orca): pick lists them under agents"""
    agents = pick_candidate.get("agents") if isinstance(pick_candidate, dict) else None
    names = agents.get(tool_name) if isinstance(agents, dict) else None
    return [name for name in names if isinstance(name, str) and name] if isinstance(names, list) else []
