"""First use of pro-orchestra: one plain-language card with a recommended answer to the open setup questions
Offered with a plain `setup` while this computer has no orchestra settings and no run; `setup --recommended` takes its answers
"""
from __future__ import annotations

import os
from pathlib import Path

from . import agent_folders, config, first_use, run_lookup, runtimes, setup_flow, strings
from .setup_answers import ANSWER_APP_FLOW, ANSWER_SUCCESSION, ANSWER_UNLIMITED, UNLIMITED_NONE

SKILL_ID = "pro-orchestra"
SCRIPT = Path(__file__).resolve().parents[1] / "orchestra_cli.py"
# Merges and releases, and work moving to another account: one yes to the card never answers these
NEVER_RECOMMENDED = (ANSWER_APP_FLOW, ANSWER_SUCCESSION)
# One graphics card serves one worker well
LOCAL_WORKER_LIMIT = 1
_is_offer_allowed = True


def keep_cards_from_children() -> None:
    """The CLIs this one runs show no card of their own; whether the caller allowed one here is remembered"""
    global _is_offer_allowed
    _is_offer_allowed = os.environ.get(first_use.OFF_ENV) != first_use.OFF_VALUE
    os.environ[first_use.OFF_ENV] = first_use.OFF_VALUE


def has_own_settings(data: dict) -> bool:
    return bool(data.get(config.SECTION_KEY)) or bool(run_lookup.all_runs())


def recommended_answers(texts: strings.Strings, detection: setup_flow.Detection, effective: config.Effective, answers: dict) -> list:
    """["id=value", ...] for every open question with a safe answer; a question without one stays open"""
    found = []
    for question in setup_flow.open_questions(texts, detection, effective, answers):
        value = question["recommended"]
        if question["id"] == ANSWER_UNLIMITED:
            model = _usable_local_model(detection)
            value = f"{model}#{LOCAL_WORKER_LIMIT}" if model else UNLIMITED_NONE
        if isinstance(value, str) and question["id"] not in NEVER_RECOMMENDED:
            found.append(f"{question['id']}={value}")
    return found


def attach(payload: dict, detection: setup_flow.Detection) -> None:
    """Add the offer to the answer of a plain setup (every child process has ended by now)"""
    if not _is_offer_allowed:
        return
    os.environ.pop(first_use.OFF_ENV, None)
    field = first_use.offer(config.config_path(), SKILL_ID, has_own_settings, lambda: _versions(detection),
                            first_use.command(SCRIPT, "setup", "--decline"))
    if field:
        payload["first_use"] = field
        # The card replaces the questions: asking both would repeat them
        payload["next"] = first_use.CARD_STEPS


def decline() -> bool:
    return first_use.record(config.config_path(), SKILL_ID, first_use.DECLINED)


def accept() -> bool:
    return first_use.record(config.config_path(), SKILL_ID, first_use.ACCEPTED)


def _versions(detection: setup_flow.Detection) -> dict | None:
    if not detection.runtime_names:
        return None
    found = {}
    for language in first_use.CARD_LANGUAGES:
        texts = strings.Strings(language)
        lines = [texts.text("first_use.intro")]
        if _usable_local_model(detection):
            lines.append(texts.text("first_use.local", model=_usable_local_model(detection).partition(":")[2]))
        elif _local_models(detection):
            lines.append(texts.text("first_use.local_unusable"))
        lines += [texts.text("first_use.rest"), texts.text("first_use.choices")]
        found[language] = {"card": "\n".join(lines),
                           "yes": first_use.command(SCRIPT, "setup", "--recommended", "--apply", "--yes", "--lang", language),
                           "change": texts.text("first_use.change")}
    return found


def _local_models(detection: setup_flow.Detection) -> list:
    """agent:model of the custom models whose address is this computer"""
    return [f"{folder['agent']}:{model}" for folder in detection.agent_folders
            for model in agent_folders.local_models_in(Path(folder["folder"]))]


def _usable_local_model(detection: setup_flow.Detection) -> str | None:
    """The first of them that a detected app can start as a worker"""
    detected = [runtime for runtime in runtimes.detected() if runtime.name in detection.runtime_names]
    return next((entry for entry in _local_models(detection)
                 if any(runtime.can_run_unlimited(entry.partition(":")[0]) for runtime in detected)), None)
