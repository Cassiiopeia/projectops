"""Setup answers: `id=value` pairs from --answer, checked one by one, and the user-layer patch they make
An answer id is the config key it sets (runtimes.preferred, tiers.top, ...), so the patch needs no mapping table
"""
from __future__ import annotations

import re
from typing import Optional, Union

from . import runtimes
from .defaults import DEFAULTS, TIER_ORDER, WORKER_MODES
from .refusal import Refusal
from .runtimes.base import PERMISSION_CHOICES, checked_identifier
from .succession_policy import POLICIES

ANSWER_RUNTIME = "runtimes.preferred"
ANSWER_WORKER_MODE = "workers.mode"
ANSWER_PERMISSIONS = "workers.permissions"
ANSWER_WORKER_EFFORT = "workers.effort"
ANSWER_SUCCESSION = "lead.succession"
ANSWER_ALLOW = "lead.allow"
ANSWER_ON_LIMIT = "lead.on_limit"
ON_LIMIT_CHOICES = ("tell", "wait", "successor")
# Flow of an app project; the choices are the shipped flows and none (a flow of your own is set in config.json)
ANSWER_APP_FLOW = "flow.app"
APP_FLOW_CHOICES = (*DEFAULTS["flows"], "none")
TIER_ANSWER_PREFIX = "tiers."
# Runtime settings (runtimes.<name>.<key>) are answered too; each adapter checks its own values
RUNTIME_SETTING_CHECKERS = runtimes.setting_answer_ids()
KNOWN_ANSWER_IDS = (ANSWER_RUNTIME, ANSWER_WORKER_MODE, ANSWER_PERMISSIONS, ANSWER_WORKER_EFFORT, *RUNTIME_SETTING_CHECKERS,
                    ANSWER_SUCCESSION, ANSWER_ALLOW, ANSWER_ON_LIMIT, ANSWER_APP_FLOW,
                    *(f"{TIER_ANSWER_PREFIX}{tier}" for tier in reversed(TIER_ORDER)))
# provider:model, no spaces or commas (the model part may hold colons)
TARGET_PATTERN = re.compile(r"[^\s,:]+:[^\s,]+")
# usage-guard profile alias form claude:.claude-b (a model name never starts with a dot): aliases do not belong in model settings
ALIAS_MARKER = ":."
ALLOW_DELIMITER = ","
ANSWER_DELIMITER = "="


def tier_answer_id(tier: str) -> str:
    return f"{TIER_ANSWER_PREFIX}{tier}"


def parse(raw_answers) -> Union[dict, Refusal]:
    """["id=value", ...] > {id: checked value}; the first unknown id or bad value is refused (a later answer to an id wins)
    Checked values: a text, or a list of text for lead.allow; a runtime setting or workers.effort answered "unset" is None
    """
    answers: dict = {}
    for raw in raw_answers or []:
        answer_id, separator, text = str(raw).partition(ANSWER_DELIMITER)
        answer_id, text = answer_id.strip(), text.strip()
        if not separator:
            return Refusal("bad_answer", {"answer_id": answer_id or str(raw), "reason": "write it as id=value"})
        if answer_id not in KNOWN_ANSWER_IDS:
            return Refusal("unknown_answer", {"answer_id": answer_id, "known": list(KNOWN_ANSWER_IDS)})
        value, problem = _checked_value(answer_id, text)
        if problem:
            return Refusal("bad_answer", {"answer_id": answer_id, "reason": problem})
        answers[answer_id] = value
    return answers


def user_patch(answers: dict) -> dict:
    """The user layer (config.json orchestra) change the answers make, as nested keys; an unset runtime setting adds nothing"""
    patch: dict = {}
    for answer_id, value in answers.items():
        if value is None:
            continue
        node = patch
        *parents, leaf = answer_id.split(".")
        for parent in parents:
            node = node.setdefault(parent, {})
        node[leaf] = value
    return patch


def _checked_value(answer_id: str, text: str) -> tuple:
    """(value, None) or (None, why the text is not usable)"""
    if not text:
        return None, "the value is empty"
    if answer_id == ANSWER_RUNTIME:
        return (text, None) if text in runtimes.names() else (None, f"use one of {', '.join(runtimes.names())}")
    if answer_id == ANSWER_WORKER_MODE:
        return (text, None) if text in WORKER_MODES else (None, f"use one of {', '.join(WORKER_MODES)}")
    if answer_id == ANSWER_PERMISSIONS:
        return (text, None) if text in PERMISSION_CHOICES else (None, f"use one of {', '.join(PERMISSION_CHOICES)}")
    if answer_id == ANSWER_WORKER_EFFORT:
        return checked_identifier(text)
    if answer_id in RUNTIME_SETTING_CHECKERS:
        return RUNTIME_SETTING_CHECKERS[answer_id](text)
    if answer_id == ANSWER_SUCCESSION:
        return (text, None) if text in POLICIES else (None, f"use one of {', '.join(POLICIES)}")
    if answer_id == ANSWER_APP_FLOW:
        return (text, None) if text in APP_FLOW_CHOICES else (None, f"use one of {', '.join(APP_FLOW_CHOICES)}")
    if answer_id == ANSWER_ALLOW:
        return _checked_allow(text)
    if answer_id == ANSWER_ON_LIMIT:
        return (text, None) if text in ON_LIMIT_CHOICES else (None, f"use one of {', '.join(ON_LIMIT_CHOICES)}")
    return _checked_target(text)


def _checked_allow(text: str) -> tuple:
    entries = [entry.strip() for entry in text.split(ALLOW_DELIMITER) if entry.strip()]
    problems = [problem for problem in (_target_problem(entry) for entry in entries) if problem]
    if not entries:
        return None, "name at least one provider:model"
    return (None, problems[0]) if problems else (entries, None)


def _checked_target(text: str) -> tuple:
    problem = _target_problem(text)
    return (None, problem) if problem else (text, None)


def _target_problem(entry: str) -> Optional[str]:
    if ALIAS_MARKER in entry:
        return f"'{entry}' looks like a profile alias; name a provider:model"
    return None if TARGET_PATTERN.fullmatch(entry) else f"'{entry}' is not provider:model"
