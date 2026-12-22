"""Setup: what this machine has, the few questions detection cannot settle, and the settings an answer set writes
Questions: runtime (only with several detected), worker mode (only when the machine offers two ways or more), tier models
(only when usage-guard shows no profile serves the configured model), succession (only with two or more usable profiles),
allow list (only for the allow-list policy), unlimited profiles (only when omp or pi folders hold custom models), what to do
at a usage limit
A model id is never guessed: a tier question has no options and no recommended answer. Runtime settings are not asked:
`--answer runtimes.<runtime>.<key>=<value>` sets one when the user wants to
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import agent_folders, flows, plugin_coverage, project, runtimes, usage
from .config import LAYER_DEFAULT, LAYER_PROJECT, Effective
from .defaults import (DEFAULTS, TIER_ORDER, WORKER_MODE_AUTO, WORKER_MODE_OPEN_TABS, WORKER_MODE_SPAWN,
                       WORKER_MODE_SUBAGENT)
from .setup_answers import (ANSWER_APP_FLOW, APP_FLOW_CHOICES, ANSWER_ALLOW, ANSWER_ON_LIMIT, ANSWER_RUNTIME, ANSWER_SUCCESSION, ANSWER_UNLIMITED,
                            ANSWER_WORKER_MODE, ON_LIMIT_CHOICES, UNLIMITED_NONE, tier_answer_id)
from .strings import Strings
from .succession_policy import POLICIES, POLICY_ALLOW_LIST, parse_target

# usage-guard pick rejection kinds that mean the owner's model rules forbid the model on that profile (not a usage stop)
MODEL_RULE_REJECTION_KINDS = ("model_deny", "model_only")
# The profile count from which a succession policy is worth asking about
MIN_PROFILES_FOR_SUCCESSION = 2


@dataclass(frozen=True)
class Detection:
    """runtime_names: detected runtimes in registry order; profiles: usage-guard rows (empty when it could not answer)
    pick_answers: usage-guard pick per tier model name; usage_problem: usage-guard's error code, None when it answered
    """
    runtime_names: list
    profiles: list
    pick_answers: dict
    usage_problem: Optional[str]
    plugin_rows: list = field(default_factory=list)
    worker_modes: list = field(default_factory=list)
    is_app_project: bool = False
    # omp and pi agent folders with their custom models (agent_folders.detect)
    agent_folders: list = field(default_factory=list)

    @property
    def unlimited_suggestions(self) -> list:
        """unlimited_profiles entries for the custom models found, for the owner to confirm"""
        return agent_folders.suggested_profiles(self.agent_folders)

    @property
    def usable_profile_count(self) -> int:
        """Profiles usage-guard reads with status ok (a stale login or an error row cannot take the lead)"""
        return sum(1 for profile in self.profiles if profile.status == usage.STATUS_OK)


def detect(effective: Effective) -> Detection:
    """Runtimes, usage-guard profiles with one pick per configured tier model, and the plugin state per Claude profile folder"""
    model_names = sorted({target.model for target in _tier_targets(effective).values() if target is not None and target.model})
    try:
        profiles, pick_answers = usage.read_status_and_picks(model_names)
        problem = None
    except usage.UsageGuardError as error:
        profiles, pick_answers, problem = [], {}, error.code
    detected = runtimes.detected()
    return Detection([runtime.name for runtime in detected], profiles, pick_answers, problem,
                     plugin_coverage.coverage(), available_worker_modes(detected),
                     flows.project_type(project.detect(Path.cwd()).root) == flows.APP_PROJECT, agent_folders.detect())


def available_worker_modes(detected: list) -> list:
    """Worker modes this machine can serve besides auto: in-process sub-agents, new sessions, open idle tabs"""
    modes = []
    if any(runtime.can_hand_to_open_worker for runtime in detected):
        modes.append(WORKER_MODE_OPEN_TABS)
    if any(runtime.is_separate_session for runtime in detected):
        modes.append(WORKER_MODE_SPAWN)
    if any(not runtime.is_separate_session for runtime in detected):
        modes.append(WORKER_MODE_SUBAGENT)
    return modes


def open_questions(texts: Strings, detection: Detection, effective: Effective, answers: dict) -> list:
    """[{id, text, options, recommended}] still worth asking, in asking order (questions that depend on an earlier answer wait for it)"""
    questions = []
    if _is_runtime_open(detection, effective, answers):
        # Registry order puts the in-process runtime first: it needs no other setup
        questions.append(_question(ANSWER_RUNTIME, texts.text("setup.question.runtime", runtimes=", ".join(detection.runtime_names)),
                                   detection.runtime_names, detection.runtime_names[0]))
    if _is_worker_mode_open(detection, effective, answers):
        questions.append(_question(ANSWER_WORKER_MODE, texts.text("setup.question.worker_mode",
                                                                  modes=", ".join(detection.worker_modes)),
                                   [WORKER_MODE_AUTO, *detection.worker_modes], WORKER_MODE_AUTO))
    for tier in reversed(TIER_ORDER):
        if tier_answer_id(tier) not in answers and _is_tier_model_unserved(tier, detection, effective):
            questions.append(_question(tier_answer_id(tier), texts.text(
                "setup.question.tier", tier=tier, model=effective.get(f"tiers.{tier}"), providers=_provider_names(detection)), [], None))
    if _is_succession_open(detection, effective, answers):
        questions.append(_question(ANSWER_SUCCESSION, texts.text("setup.question.succession", profile_count=detection.usable_profile_count),
                                   list(POLICIES), effective.get(ANSWER_SUCCESSION)))
    if answers.get(ANSWER_SUCCESSION) == POLICY_ALLOW_LIST and ANSWER_ALLOW not in answers and not effective.get(ANSWER_ALLOW):
        questions.append(_question(ANSWER_ALLOW, texts.text("setup.question.allow"), [], effective.get(f"tiers.{TIER_ORDER[-1]}")))
    # A custom model may still be a paid API: only the owner says which ones cost no quota
    suggestions = detection.unlimited_suggestions
    if suggestions and ANSWER_UNLIMITED not in answers and effective.sources.get(ANSWER_UNLIMITED, LAYER_DEFAULT) == LAYER_DEFAULT:
        options = [f"{entry['agent']}:{entry['model']}" for entry in suggestions]
        questions.append(_question(ANSWER_UNLIMITED, texts.text("setup.question.unlimited", models=", ".join(options)),
                                   [*options, UNLIMITED_NONE], None))
    # Starting another account by itself costs money, so it is asked and never assumed
    if ANSWER_ON_LIMIT not in answers and effective.sources.get(ANSWER_ON_LIMIT, LAYER_DEFAULT) == LAYER_DEFAULT:
        questions.append(_question(ANSWER_ON_LIMIT, texts.text("setup.question.on_limit"), list(ON_LIMIT_CHOICES),
                                   effective.get(ANSWER_ON_LIMIT)))
    # Asked once, in an app project: a store build takes long, so what follows a task decides how long anyone waits
    if detection.is_app_project and ANSWER_APP_FLOW not in answers and effective.sources.get(ANSWER_APP_FLOW, LAYER_DEFAULT) == LAYER_DEFAULT:
        questions.append(_question(ANSWER_APP_FLOW, texts.text("setup.question.app_flow"), list(APP_FLOW_CHOICES),
                                   APP_FLOW_CHOICES[0]))
    return questions


def recommended_project_layer(effective: Effective, answers: dict) -> dict:
    """The shared lead policy for version.yml: succession (allow list with it) and when_exhausted; never a profile alias"""
    succession = answers.get(ANSWER_SUCCESSION) or effective.get(ANSWER_SUCCESSION)
    lead = {"succession": succession, "when_exhausted": effective.get("lead.when_exhausted") or DEFAULTS["lead"]["when_exhausted"]}
    allow = answers.get(ANSWER_ALLOW) or effective.get(ANSWER_ALLOW)
    if succession == POLICY_ALLOW_LIST and allow:
        lead["allow"] = list(allow)
    return {"lead": lead}


def has_project_layer(effective: Effective) -> bool:
    """version.yml already holds an orchestra block"""
    return any(source == LAYER_PROJECT for source in effective.sources.values())


def _question(answer_id: str, text: str, options: list, recommended) -> dict:
    return {"id": answer_id, "text": text, "options": list(options), "recommended": recommended}


def _is_runtime_open(detection: Detection, effective: Effective, answers: dict) -> bool:
    if len(detection.runtime_names) < 2 or ANSWER_RUNTIME in answers:
        return False
    return effective.get(ANSWER_RUNTIME) not in detection.runtime_names


def _is_worker_mode_open(detection: Detection, effective: Effective, answers: dict) -> bool:
    """Two ways or more to start a worker, and no layer above the defaults chose one yet (asked once, then remembered)"""
    if len(detection.worker_modes) < 2 or ANSWER_WORKER_MODE in answers:
        return False
    return effective.sources.get(ANSWER_WORKER_MODE, LAYER_DEFAULT) == LAYER_DEFAULT


def _is_succession_open(detection: Detection, effective: Effective, answers: dict) -> bool:
    if detection.usable_profile_count < MIN_PROFILES_FOR_SUCCESSION or ANSWER_SUCCESSION in answers:
        return False
    # A value another layer already sets is the user's decision, not a default
    return effective.sources.get(ANSWER_SUCCESSION, LAYER_DEFAULT) == LAYER_DEFAULT


def _tier_targets(effective: Effective) -> dict:
    return {tier: parse_target(effective.get(f"tiers.{tier}")) for tier in TIER_ORDER}


def _is_tier_model_unserved(tier: str, detection: Detection, effective: Effective) -> bool:
    """usage-guard answered and lists profiles, yet none of the model's provider is free of a model rule against that model
    Without an answer, or without profiles, nothing can be told, so nothing is asked
    """
    if detection.usage_problem or not detection.profiles:
        return False
    target = _tier_targets(effective)[tier]
    if target is None or not target.provider or not target.model:
        return True
    blocked_aliases = _model_blocked_aliases(detection.pick_answers.get(target.model))
    return not any(profile.provider == target.provider and profile.profile_alias not in blocked_aliases
                   for profile in detection.profiles)


def _model_blocked_aliases(pick_answer) -> set:
    rejected = pick_answer.get("rejected") if isinstance(pick_answer, dict) else None
    return {row.get("alias") for row in rejected or []
            if isinstance(row, dict) and row.get("kind") in MODEL_RULE_REJECTION_KINDS}


def _provider_names(detection: Detection) -> str:
    return ", ".join(sorted({profile.provider for profile in detection.profiles if profile.provider}))
