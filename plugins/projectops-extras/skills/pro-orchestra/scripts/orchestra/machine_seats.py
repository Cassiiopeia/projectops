"""Seats of a capped model on the computer that serves it, asked for by a lead on another one

There: `machine seat take|give` (no run). Here: dispatch asks through a short helper call and reads its reply.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import model_seats
from .runtimes.base import PERMISSIONS_SETTING

# Agents that serve no model of their own: asked only when this computer's config declares their model as capped
SUBSCRIPTION_AGENTS = ("claude", "codex", "gemini", "copilot", "cursor")
# The helper runs the command there; never the capped model, which it would load
HELPER_AGENT = "claude"
HELPER_MODEL = "claude-haiku-5-5"
HELPER_EFFORT = "low"
CODE_TAKEN = "seat_taken"
CODE_NOT_CAPPED = "seat_not_capped"
CODE_FULL = "model_seats_full"
CODE_GIVEN = "seat_given"
TAKE_CODES = (CODE_TAKEN, CODE_NOT_CAPPED, CODE_FULL)


def holder_of(run_id: str, task_id: str) -> str:
    """The same task asks again with the same name, so it never holds two seats"""
    return f"{run_id}:{task_id}"


def has_to_ask(effective, agent: str, model: str) -> bool:
    return agent.partition("-")[0] not in SUBSCRIPTION_AGENTS or model_seats.of_machine_worker(effective, None, agent, model) is not None


def take(effective, model: str, holder: str) -> dict:
    """Run on the serving computer: model is <agent>/<model id>"""
    agent, _, model_id = model.partition("/")
    seat = model_seats.of_machine_worker(effective, None, agent, model_id)
    if seat is None:
        return {"ok": True, "code": CODE_NOT_CAPPED}
    outcome = model_seats.take_external(seat, holder)
    if isinstance(outcome, dict):
        return {"ok": True, "code": CODE_TAKEN, "name": seat.name}
    return {"ok": False, "code": outcome.code, "details": outcome.details}


def give(holder: str) -> dict:
    return {"ok": True, "code": CODE_GIVEN, "count": model_seats.give_external(holder)}


def helper_call(runtime, machine, words: str, title: str, permissions) -> dict:
    """A short worker on that computer that runs one `machine seat` command and replies with its output"""
    python = "python" if machine.os == "windows" else "python3"
    prompt = (f"Run exactly one command with {python}: the file .projectops/bin/projectops_cli.py under your user home folder, "
              f"with the arguments `orchestra machine seat {words}`. Change nothing and do nothing else. "
              "Your final reply is the command's output, unchanged (the error text if it fails).")
    return runtime.spawn_call(prompt, HELPER_AGENT, HELPER_MODEL, "", {}, title, {PERMISSIONS_SETTING: permissions},
                              provider=HELPER_AGENT, machine=machine.target(), effort=HELPER_EFFORT)


def read_reply(path: str) -> Optional[dict]:
    """The answer of `seat take` inside the helper's reply; None when there is none (offline, older version)"""
    try:
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    decoder, found, position = json.JSONDecoder(), None, text.find("{")
    while position >= 0:
        try:
            value, end = decoder.raw_decode(text, position)
        except ValueError:
            value, end = None, position + 1
        if isinstance(value, dict) and value.get("code") in TAKE_CODES:
            found = value
        position = text.find("{", end)
    return found
