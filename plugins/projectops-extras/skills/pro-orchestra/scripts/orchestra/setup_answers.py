"""Setup answers: `id=value` pairs from --answer, checked one by one, and the user-layer patch they make
An answer id is the config key it sets (runtimes.preferred, tiers.top, ...), so the patch needs no mapping table
"""
from __future__ import annotations

import re
from typing import Optional, Union

from . import agent_folders, runtimes, unlimited
from .defaults import DEFAULTS, TIER_ORDER, WORKER_MODES
from .refusal import Refusal
from .runtimes.base import PERMISSION_CHOICES, checked_identifier
from .spend import SPEND_LEVELS
from .succession_policy import POLICIES

ANSWER_RUNTIME = "runtimes.preferred"
ANSWER_WORKER_MODE = "workers.mode"
ANSWER_PERMISSIONS = "workers.permissions"
ANSWER_WORKER_EFFORT = "workers.effort"
ANSWER_WORKER_MAX_MODEL = "workers.max_model"
ANSWER_SPEND = "spend"
ANSWER_SUCCESSION = "lead.succession"
ANSWER_ALLOW = "lead.allow"
ANSWER_ON_LIMIT = "lead.on_limit"
ON_LIMIT_CHOICES = ("tell", "wait", "successor")
# Flow of an app project; the choices are the shipped flows and none (a flow of your own is set in config.json)
ANSWER_APP_FLOW = "flow.app"
APP_FLOW_CHOICES = (*DEFAULTS["flows"], "none")
# Unlimited profiles: agent:model[@tier+tier], comma separated, or none (an empty list: the question is not asked again)
ANSWER_UNLIMITED = unlimited.UNLIMITED_KEY
UNLIMITED_NONE = "none"
UNLIMITED_TIER_MARK = "@"
UNLIMITED_TIER_DELIMITER = "+"
# Trailing #N or #N/M of an unlimited entry: workers at once on this computer / of one lead
UNLIMITED_LIMIT_PATTERN = re.compile(r"#(\d+)(?:/(\d+))?$")
TIER_ANSWER_PREFIX = "tiers."
# Runtime settings (runtimes.<name>.<key>) are answered too; each adapter checks its own values
RUNTIME_SETTING_CHECKERS = runtimes.setting_answer_ids()
KNOWN_ANSWER_IDS = (ANSWER_RUNTIME, ANSWER_WORKER_MODE, ANSWER_PERMISSIONS, ANSWER_WORKER_EFFORT,
                    ANSWER_WORKER_MAX_MODEL, ANSWER_SPEND, *RUNTIME_SETTING_CHECKERS,
                    ANSWER_SUCCESSION, ANSWER_ALLOW, ANSWER_ON_LIMIT, ANSWER_APP_FLOW, ANSWER_UNLIMITED,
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
    workers.max_model answered "unset" is None too, and is written as null to lift an earlier cap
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
        # A cap has to be removable: null overrides the saved value, other unset settings are left alone
        if value is None and answer_id != ANSWER_WORKER_MAX_MODEL:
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
    if answer_id in (ANSWER_WORKER_EFFORT, ANSWER_WORKER_MAX_MODEL):
        return checked_identifier(text)
    if answer_id in RUNTIME_SETTING_CHECKERS:
        return RUNTIME_SETTING_CHECKERS[answer_id](text)
    if answer_id == ANSWER_SPEND:
        return (text, None) if text in SPEND_LEVELS else (None, f"use one of {', '.join(SPEND_LEVELS)}")
    if answer_id == ANSWER_SUCCESSION:
        return (text, None) if text in POLICIES else (None, f"use one of {', '.join(POLICIES)}")
    if answer_id == ANSWER_APP_FLOW:
        return (text, None) if text in APP_FLOW_CHOICES else (None, f"use one of {', '.join(APP_FLOW_CHOICES)}")
    if answer_id == ANSWER_ALLOW:
        return _checked_allow(text)
    if answer_id == ANSWER_UNLIMITED:
        return _checked_unlimited(text)
    if answer_id == ANSWER_ON_LIMIT:
        return (text, None) if text in ON_LIMIT_CHOICES else (None, f"use one of {', '.join(ON_LIMIT_CHOICES)}")
    return _checked_target(text)


def _checked_allow(text: str) -> tuple:
    entries = [entry.strip() for entry in text.split(ALLOW_DELIMITER) if entry.strip()]
    problems = [problem for problem in (_target_problem(entry) for entry in entries) if problem]
    if not entries:
        return None, "name at least one provider:model"
    return (None, problems[0]) if problems else (entries, None)


def _checked_unlimited(text: str) -> tuple:
    """agent:model[@low+mid][#N[/M]], ... > unlimited_profiles entries (alias made from agent and model); none > []"""
    if text == UNLIMITED_NONE:
        return [], None
    entries: list = []
    for item in (part.strip() for part in text.split(ALLOW_DELIMITER) if part.strip()):
        limited = UNLIMITED_LIMIT_PATTERN.search(item)
        limits = dict(zip(unlimited.LIMIT_KEYS, (int(number) for number in limited.groups() if number))) if limited else {}
        agent, separator, model = (item[:limited.start()] if limited else item).partition(":")
        model, mark, tier_text = model.rpartition(UNLIMITED_TIER_MARK) if UNLIMITED_TIER_MARK in model else (model, "", "")
        tiers = tier_text.split(UNLIMITED_TIER_DELIMITER) if mark else []
        if mark and any(tier not in TIER_ORDER for tier in tiers):
            model, tiers = f"{model}{mark}{tier_text}", []
        entry = {"alias": agent_folders.alias_for(agent, model, {known["alias"] for known in entries}), "agent": agent,
                 "model": model, "tiers": tiers or list(unlimited.DEFAULT_TIERS), **limits}
        problem = "write it as agent:model" if not separator else unlimited.entry_problem(entry)
        if problem:
            return None, f"'{item}': {problem}"
        entries.append(entry)
    return (entries, None) if entries else (None, f"name at least one agent:model, or {UNLIMITED_NONE}")


def _checked_target(text: str) -> tuple:
    problem = _target_problem(text)
    return (None, problem) if problem else (text, None)


def _target_problem(entry: str) -> Optional[str]:
    if ALIAS_MARKER in entry:
        return f"'{entry}' looks like a profile alias; name a provider:model"
    return None if TARGET_PATTERN.fullmatch(entry) else f"'{entry}' is not provider:model"
