"""orchestra.assign: who does which work (profile, model, effort, ceiling, hint), and the tier of a model name
From the user's own config layers; the repository's version.yml may only lower a ceiling, never choose an account or model
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .defaults import TIER_ORDER

ASSIGN_KEY = "assign"
MODEL_TIERS_KEY = "model_tiers"
MATCH_ROLES = ("lead", "worker", "subagent")
WHEN_NONE_NEXT = "next"   # the normal tiers way (the ceiling still holds)
WHEN_NONE_WAIT = "wait"
WHEN_NONE_ASK = "ask"
WHEN_NONE = (WHEN_NONE_NEXT, WHEN_NONE_WAIT, WHEN_NONE_ASK)
ENTRY_KEYS = ("id", "match", "use", "max_tier", "when_none", "not_the_implementer", "hint", "persona")
USE_KEYS = ("profile", "provider", "model", "effort")
# Claude model families: the alias, a full id and any version of it are the same tier
FAMILY_TIERS = {"haiku": "low", "sonnet": "mid", "opus": "top", "fable": "top"}
# What a repository entry may carry
SHARED_KEYS = ("id", "match", "max_tier")


@dataclass(frozen=True)
class Assignment:
    """What holds for one kind and role: the entry that says who does it, and the lowest ceiling of every matching entry"""
    use: tuple = ()
    when_none: str = WHEN_NONE_NEXT
    hint: Optional[str] = None
    not_the_implementer: bool = False
    max_tier: Optional[str] = None
    entry_id: Optional[str] = None

    @property
    def is_set(self) -> bool:
        return bool(self.use or self.max_tier or self.hint)


@dataclass
class Assignments:
    entries: list = field(default_factory=list)       # (layer priority, entry) of the user's layers
    shared: list = field(default_factory=list)        # ceilings of version.yml
    model_tiers: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)      # a dispatch is refused while there is one: a lost ceiling is not safe
    warnings: list = field(default_factory=list)

    def resolve(self, kind: str, role: str) -> Assignment:
        """Most specific entry with a use list wins (kind and role, then kind, then role; a later layer breaks a tie)
        max_tier is the lowest of all matching entries, the repository's included
        """
        matching = [(priority, entry) for priority, entry in self.entries if _matches(entry, kind, role)]
        matching.sort(key=lambda item: (_specificity(item[1]), item[0]))
        ceilings = [entry["max_tier"] for _priority, entry in matching if entry.get("max_tier")]
        ceilings += [entry["max_tier"] for entry in self.shared if entry.get("max_tier") and _matches(entry, kind, role)]
        chosen = next((entry for _priority, entry in reversed(matching) if entry.get("use")),
                      matching[-1][1] if matching else {})
        hints = [entry["hint"] for _priority, entry in matching if entry.get("hint")]
        return Assignment(use=tuple(chosen.get("use") or ()), when_none=chosen.get("when_none", WHEN_NONE_NEXT),
                          hint=chosen.get("hint") or (hints[-1] if hints else None),
                          not_the_implementer=bool(chosen.get("not_the_implementer")),
                          max_tier=min(ceilings, key=TIER_ORDER.index) if ceilings else None, entry_id=chosen.get("id"))

    def tier_of(self, model: str) -> Optional[str]:
        """Tier of a model name (with or without provider:): the user's model_tiers, else the Claude family; None unknown"""
        name = bare_model(model)
        for key, tier in self.model_tiers.items():
            known = bare_model(key)
            # A version after the user's name is the same model (name-2, name-2-1)
            if name == known or re.fullmatch(re.escape(known) + r"(-\d+)+", name):
                return tier
        family = model_family(name)
        return FAMILY_TIERS.get(family)

    def is_within(self, model: str, max_tier: Optional[str]) -> bool:
        """False above the ceiling, and for a model of unknown tier while there is a ceiling"""
        if not max_tier:
            return True
        tier = self.tier_of(model)
        return tier is not None and TIER_ORDER.index(tier) <= TIER_ORDER.index(max_tier)


def bare_model(model: str) -> str:
    """claude:claude-opus-5-5[1m] > claude-opus-5-5"""
    return re.sub(r"\[[^\]]*\]", "", str(model).split(":")[-1]).strip().lower()


def model_family(model: str) -> str:
    """opus, claude-opus-5-5 and claude-3-5-sonnet-20260101 > their Claude family; any other name stays as it is"""
    name = bare_model(model)
    words = name.split("-")
    if name in FAMILY_TIERS or words[0] == "claude":
        return next((word for word in words if word in FAMILY_TIERS), name)
    return name


def _matches(entry: dict, kind: str, role: str) -> bool:
    match = entry.get("match") or {}
    return (not match.get("kinds") or kind in match["kinds"]) and (not match.get("roles") or role in match["roles"])


def _specificity(entry: dict) -> int:
    match = entry.get("match") or {}
    return (2 if match.get("kinds") else 0) + (1 if match.get("roles") else 0)


def entry_problem(entry) -> Optional[str]:
    """Why an entry cannot be used, or None"""
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
        return "every assign entry is a mapping with an id"
    name = f"assign {entry['id']}"
    unknown = sorted(set(entry) - set(ENTRY_KEYS))
    if unknown:
        return f"{name}: unknown keys {', '.join(unknown)}"
    match = entry.get("match", {})
    if (not isinstance(match, dict) or set(match) - {"kinds", "roles"}
            or any(not isinstance(value, list) for value in match.values())):
        return f"{name}: match takes the lists kinds and roles"
    if set(match.get("roles", [])) - set(MATCH_ROLES):
        return f"{name}: roles are {', '.join(MATCH_ROLES)}"
    if entry.get("max_tier") not in (None, *TIER_ORDER):
        return f"{name}: max_tier is one of {', '.join(TIER_ORDER)}"
    if entry.get("when_none", WHEN_NONE_NEXT) not in WHEN_NONE:
        return f"{name}: when_none is one of {', '.join(WHEN_NONE)}"
    for use in entry.get("use", []):
        if not isinstance(use, dict) or set(use) - set(USE_KEYS) or not isinstance(use.get("model"), str):
            return f"{name}: each use has a model and only {', '.join(USE_KEYS)}"
        if not (use.get("profile") or use.get("provider")):
            return f"{name}: each use names a profile or a provider"
    return None


def merge(owned_layers: list, shared_layer: dict) -> Assignments:
    """owned_layers: the user's (user, personal) config mappings, lowest first; shared_layer: version.yml's"""
    result = Assignments()
    for priority, layer in enumerate(owned_layers):
        tiers = layer.get(MODEL_TIERS_KEY)
        for model, tier in (tiers.items() if isinstance(tiers, dict) else []):
            if tier in TIER_ORDER:
                result.model_tiers[model] = tier
            else:
                result.problems.append(f"model_tiers {model}: the tier is one of {', '.join(TIER_ORDER)}")
        for entry in _entry_list(layer, result.problems):
            problem = entry_problem(entry)
            if problem:
                result.problems.append(problem)
            else:
                result.entries.append((priority, entry))
    if MODEL_TIERS_KEY in shared_layer:
        result.warnings.append("version.yml model_tiers is ignored: only your own config ranks models")
    for entry in _entry_list(shared_layer, result.problems):
        problem = entry_problem(entry)
        if problem:
            result.problems.append(f"version.yml {problem}")
            continue
        extra = sorted(set(entry) - set(SHARED_KEYS))
        if extra:
            result.warnings.append(f"version.yml assign {entry['id']}: {', '.join(extra)} ignored (a repository only lowers max_tier)")
        result.shared.append({key: entry[key] for key in SHARED_KEYS if key in entry})
    return result


def _entry_list(layer: dict, problems: list) -> list:
    """The list of config.json, or the mapping keyed by id that version.yml can hold"""
    value = layer.get(ASSIGN_KEY)
    if isinstance(value, dict):
        return [{**entry, "id": name} for name, entry in value.items() if isinstance(entry, dict)]
    if value is not None and not isinstance(value, list):
        problems.append("assign is a list of entries")
    return value if isinstance(value, list) else []
