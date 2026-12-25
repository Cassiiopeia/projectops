"""Stop orders the CLI returned may pass the send-loop guard of pro-usage-guard once per target session, so a
lead that already sent its limit of messages can still stop a worker. Only the exact call passes, never a text that
merely says stop. The CLI grants, the usage-guard hook consumes. Standard library only
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from . import store
from .projectops_paths import temp_dir

FOLDER_NAME = "stop-passes"


def _marker(kind: str, *parts: str) -> Path:
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]
    return temp_dir(store.SKILL_FOLDER_NAME) / FOLDER_NAME / f"{kind}-{digest}"


def grant(call: dict) -> dict:
    """Remember this send call (tool input agentId and prompt) as a stop order; returns the call"""
    tool_input = call.get("input") or {}
    if "agentId" in tool_input and "prompt" in tool_input:
        marker = _marker("order", tool_input["agentId"], tool_input["prompt"])
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    return call


def consume(agent_id: str, prompt: str) -> bool:
    """True when this exact send was granted and no stop order passed for this target before"""
    order = _marker("order", agent_id, prompt)
    if not order.is_file():
        return False
    used = _marker("used", agent_id)
    used.parent.mkdir(parents=True, exist_ok=True)
    try:
        used.touch(exist_ok=False)
    except FileExistsError:
        return False
    order.unlink(missing_ok=True)
    return True
