"""Who may take over the lead role: the succession policy as target models, the profiles that serve them, the ranking by room
A profile serves a target when its provider matches and usage-guard's pick answered go for the target's model
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .runtimes.account_signs import SESSION_SIGNS
from . import handoff_points
from .config import Effective
from .defaults import DEFAULTS, TIER_ORDER
from .usage import ProfileUsage

POLICY_SAME_MODEL = "same-model"
POLICY_SAME_PROVIDER = "same-provider"
POLICY_ALLOW_LIST = "allow-list"
POLICIES = (POLICY_SAME_MODEL, POLICY_SAME_PROVIDER, POLICY_ALLOW_LIST)
WHEN_EXHAUSTED_WAIT = "wait"
WHEN_EXHAUSTED_DOWNGRADE = "downgrade"
WHEN_EXHAUSTED_VALUES = (WHEN_EXHAUSTED_WAIT, WHEN_EXHAUSTED_DOWNGRADE)
PERCENT_FULL = 100
# Tier whose model the lead is assumed to run when nobody says which
LEAD_ASSUMED_TIER = "top"


@dataclass(frozen=True)
class Target:
    """A provider and model a successor may run (either can be None when unknown: then it is not compared)"""
    provider: Optional[str]
    model: Optional[str]

    @property
    def name(self) -> str:
        if self.provider and self.model:
            return f"{self.provider}:{self.model}"
        return self.model or self.provider or "any model"


@dataclass(frozen=True)
class Lead:
    """The current lead: its profile alias and usage row (None when unlisted), its provider and model (short name)
    is_model_explicit: the caller named the model; otherwise it is assumed from the top tier
    dropped_model: the assumed model that was left out because it belongs to another provider than the lead's
    """
    alias: Optional[str]
    profile: Optional[ProfileUsage]
    provider: Optional[str]
    model: Optional[str]
    is_model_explicit: bool
    dropped_model: Optional[str] = None


@dataclass(frozen=True)
class Successor:
    """A profile that can take over, the first target it serves, and its five_hour use (None when unreadable)"""
    profile: ProfileUsage
    target: Target
    used_percent: Optional[float]


# Reading settings

def parse_target(text, default_provider: Optional[str] = None) -> Optional[Target]:
    """provider:model > Target; a bare model name takes default_provider; anything else is None"""
    if not isinstance(text, str) or not text.strip():
        return None
    provider, separator, model = text.strip().partition(":")
    if separator:
        return Target(provider.strip() or default_provider, model.strip() or None)
    return Target(default_provider, provider)


def policy_of(effective: Effective) -> tuple:
    """(policy, note): an unknown setting falls back to the default policy, and the note says so"""
    value = effective.get("lead.succession")
    if value in POLICIES:
        return value, None
    default = DEFAULTS["lead"]["succession"]
    return default, f"lead.succession '{value}' is not one of {', '.join(POLICIES)}, so {default} applies"


def when_exhausted_of(effective: Effective) -> tuple:
    value = effective.get("lead.when_exhausted")
    if value in WHEN_EXHAUSTED_VALUES:
        return value, None
    default = DEFAULTS["lead"]["when_exhausted"]
    return default, f"lead.when_exhausted '{value}' is not one of {', '.join(WHEN_EXHAUSTED_VALUES)}, so {default} applies"


def lead_of(effective: Effective, lead_alias: Optional[str], profiles: Sequence[ProfileUsage],
            lead_model: Optional[str]) -> Lead:
    """The lead's profile row, provider and model: lead_model (provider:model or a short name), else the top tier's model
    The provider is the profile's when it is listed; an assumed model of another provider is dropped (it cannot be the lead's)
    """
    profile = next((row for row in profiles if row.profile_alias == lead_alias), None) if lead_alias else None
    named = parse_target(lead_model)
    assumed = None if named else parse_target(effective.get(f"tiers.{LEAD_ASSUMED_TIER}"))
    target = named or assumed
    provider = profile.provider if profile else (target.provider if target else None)
    model = target.model if target else None
    dropped_model = None
    if assumed and assumed.provider and provider and assumed.provider != provider:
        dropped_model, model = assumed.name, None
    return Lead(lead_alias, profile, provider, model, is_model_explicit=named is not None, dropped_model=dropped_model)


# Targets by policy

def policy_targets(effective: Effective, lead: Lead) -> list:
    """Models a successor may run, most preferred first
    same-model: the lead's model; same-provider: that, then the tier models of the lead's provider; allow-list: lead.allow
    """
    policy, _ = policy_of(effective)
    if policy == POLICY_ALLOW_LIST:
        return allow_targets(effective, lead)
    targets = [Target(lead.provider, lead.model)]
    if policy == POLICY_SAME_PROVIDER:
        targets += [target for target in _tier_targets(effective) if target.provider == lead.provider]
    return _without_repeats(targets)


def unknown_model_note(effective: Effective, lead: Lead) -> Optional[str]:
    """Note when same-model has no model to compare: it then accepts any model of the lead's provider (same-provider)"""
    if policy_of(effective)[0] != POLICY_SAME_MODEL or lead.model is not None:
        return None
    cause = (f"the assumed {lead.dropped_model} belongs to another provider than {lead.provider}" if lead.dropped_model
             else "no model is named and the top tier names none")
    return (f"the lead's model is not known ({cause}), so same-model is acting as same-provider: "
            f"any model of {lead.provider or 'any provider'} counts; pass --model to name it")


def downgrade_targets(effective: Effective, lead: Lead) -> list:
    """The models in lead.allow after the lead's own (all of them when the lead's is not listed)"""
    allowed = allow_targets(effective, lead)
    lead_positions = [position for position, target in enumerate(allowed)
                      if target.model == lead.model and target.provider in (None, lead.provider)]
    return allowed[lead_positions[0] + 1:] if lead_positions else allowed


def allow_targets(effective: Effective, lead: Lead) -> list:
    """lead.allow entries as targets (an entry without a provider takes the lead's)"""
    entries = effective.get("lead.allow")
    parsed = [parse_target(entry, lead.provider) for entry in entries] if isinstance(entries, list) else []
    return _without_repeats([target for target in parsed if target])


def model_names_to_check(effective: Effective, lead_model: Optional[str]) -> list:
    """Short model names usage-guard should answer go or stop for: the lead's, and the ones a successor may run
    lead.allow when the policy is allow-list or when_exhausted is downgrade; the tier models for same-provider
    """
    lead = lead_of(effective, None, [], lead_model)
    targets = [Target(lead.provider, lead.model)]
    if policy_of(effective)[0] == POLICY_ALLOW_LIST or when_exhausted_of(effective)[0] == WHEN_EXHAUSTED_DOWNGRADE:
        targets += allow_targets(effective, lead)
    if policy_of(effective)[0] == POLICY_SAME_PROVIDER:
        targets += _tier_targets(effective)
    names: list = []
    for target in targets:
        if target.model and target.model not in names:
            names.append(target.model)
    return names


def _tier_targets(effective: Effective) -> list:
    tiers = effective.get("tiers")
    tiers = tiers if isinstance(tiers, dict) else {}
    parsed = [parse_target(tiers.get(tier)) for tier in reversed(TIER_ORDER)]
    return [target for target in parsed if target and target.provider and target.model]


def _without_repeats(targets: Sequence[Target]) -> list:
    unique: list = []
    for target in targets:
        if target not in unique:
            unique.append(target)
    return unique


# Profiles

def serves(profile: ProfileUsage, target: Target, has_model_data: bool) -> bool:
    """Provider matches and, when usage-guard answered per model, go for the target's model"""
    if target.provider and profile.provider != target.provider:
        return False
    return not has_model_data or target.model is None or profile.is_go_for(target.model)


def allowed_profiles(effective: Effective, profiles: Sequence[ProfileUsage], lead: Lead) -> list:
    """Usable profiles of a provider the policy allows, plus the lead's own profile when usable (it is the lead's whatever the policy)"""
    providers = {target.provider for target in policy_targets(effective, lead)}
    limit = effective.get("workers.accounts_allowed")
    return [profile for profile in profiles
            if profile.is_usable and (not limit or profile.profile_alias in limit or profile.profile_alias == lead.alias) and (profile.profile_alias == lead.alias or None in providers or profile.provider in providers)]


def five_hour_used_percent(profile: ProfileUsage) -> Optional[float]:
    window = profile.five_hour
    return window.used_percent if window is not None else None


def is_roomier_than_lead(effective, profile: ProfileUsage, lead: Lead, has_model_data: bool) -> bool:
    """Passing the lead on to this account gains something: it has at least as much room to its handoff point as the lead has
    A sooner reset does not count: a successor with less room stops minutes after taking over
    Unknown use counts as a gain, and so does a lead usage-guard stops for its own named model (it cannot go on there)
    """
    mine = five_hour_used_percent(lead.profile) if lead.profile else None
    theirs = five_hour_used_percent(profile)
    is_lead_stopped = (has_model_data and lead.is_model_explicit and lead.model is not None and lead.profile is not None
                       and not lead.profile.is_go_for(lead.model))
    if is_lead_stopped or mine is None or theirs is None:
        return True
    lead_point = handoff_points.point_of(effective, lead.alias, lead.provider, lead.profile.plan)[0]
    point = handoff_points.point_of(effective, profile.profile_alias, profile.provider, profile.plan)[0]
    return point - theirs >= lead_point - mine


def is_unverifiable_vendor(provider: str, lead_provider: Optional[str]) -> bool:
    """Another vendor whose session shows no account sign: nothing can tell which account took the lead seat"""
    return provider != lead_provider and provider not in SESSION_SIGNS


def ranked_successors(targets: Sequence[Target], lead: Lead, profiles: Sequence[ProfileUsage], effective,
                      has_model_data: bool, limit: Optional[list] = None, is_lead_seat: bool = False) -> list:
    """Profiles other than the lead's that serve a target, are still below their own handoff point (they would hand over at once)
    and have at least the lead's room (is_roomier_than_lead)
    Order: the more preferred target first, then known use before unknown, then the most room, then alias
    """
    options = []
    for profile in profiles:
        if profile.profile_alias == lead.alias or not profile.is_usable or (limit and profile.profile_alias not in limit):
            continue
        if is_lead_seat and is_unverifiable_vendor(profile.provider, lead.provider):
            continue
        target_position = next((position for position, target in enumerate(targets)
                                if serves(profile, target, has_model_data)), None)
        used_percent = five_hour_used_percent(profile)
        point = handoff_points.point_of(effective, profile.profile_alias, profile.provider, profile.plan)[0]
        if target_position is None or (used_percent is not None and used_percent >= point):
            continue
        if not is_roomier_than_lead(effective, profile, lead, has_model_data):
            continue
        options.append((target_position, used_percent is None, used_percent or 0, profile.profile_alias,
                        Successor(profile, targets[target_position], used_percent)))
    return [option[-1] for option in sorted(options, key=lambda option: option[:4])]


def earliest_reset(profiles: Sequence[ProfileUsage]) -> Optional[tuple]:
    """(profile, minutes) whose five_hour window resets first; None when no profile has a reset time"""
    known = [(profile.five_hour.resets_in_minutes, profile.profile_alias, profile) for profile in profiles
             if profile.five_hour is not None and profile.five_hour.resets_in_minutes is not None]
    if not known:
        return None
    minutes, _, profile = min(known, key=lambda entry: entry[:2])
    return profile, minutes
