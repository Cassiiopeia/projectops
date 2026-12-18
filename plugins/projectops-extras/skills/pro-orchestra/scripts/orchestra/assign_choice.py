"""The use list of an assignment against what usage-guard reads now: the first entry with room, and why the others not"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Optional, Sequence, Union

from . import accounts, assign, router
from .config import Effective
from .refusal import Refusal
from .usage import ProfileUsage


# Entry name the route reason and a refusal show for an account named at dispatch
REQUESTED_ENTRY_ID = "dispatch --profile"


@dataclass(frozen=True)
class Requested:
    """The account (and model) the lead named at dispatch: profile alias, model name (None: the kind's tier model)"""
    profile: str
    model: Optional[str] = None


def model_names(assignment: assign.Assignment) -> list:
    """Models usage-guard must be asked about for this assignment"""
    return [assign.bare_model(use["model"]) for use in assignment.use]


def choose(effective: Effective, assignment: assign.Assignment, candidates: Sequence[ProfileUsage], known_aliases: list,
           lead_profile: Optional[str], successor_profile: Optional[str],
           implementers: Sequence[str] = (), skipped: Optional[list] = None) -> Union[router.Choice, Refusal, None]:
    """A Choice; a Refusal when the user must act (unknown alias, wait, ask); None: go the normal tiers way
    implementers: provider:model of the work under review, skipped while not_the_implementer is set
    """
    unknown = [use["profile"] for use in assignment.use if use.get("profile") and use["profile"] not in known_aliases]
    if unknown:
        return Refusal("unknown_profile", {"profiles": unknown, "known": known_aliases})
    skipped = [] if skipped is None else skipped
    for use in assignment.use:
        choice = _try_use(effective, assignment, use, candidates, lead_profile, successor_profile, implementers, skipped)
        if choice:
            return choice
    if assignment.use and assignment.when_none != assign.WHEN_NONE_NEXT:
        return Refusal(f"assign_{assignment.when_none}", {"entry": assignment.entry_id, "skipped": skipped,
                                                          "resets_in_minutes": _earliest_reset(candidates)})
    return None


def _try_use(effective: Effective, assignment, use: dict, candidates, lead_profile, successor_profile, implementers,
             skipped: list) -> Optional[router.Choice]:
    model = assign.bare_model(use["model"])
    wanted = use.get("profile") or use.get("provider")
    profiles = [profile for profile in candidates
                if (profile.profile_alias == use["profile"] if use.get("profile") else profile.provider == use["provider"])]
    if not profiles:
        skipped.append(f"{wanted} {model}: no such profile can be used here")
    assignments = effective.assignments
    for profile in profiles:
        label = f"{profile.profile_alias} {model}"
        qualified = f"{profile.provider}:{model}"
        if not assignments.is_within(qualified, assignment.max_tier):
            tier = assignments.tier_of(qualified)
            skipped.append(f"{label}: above the ceiling {assignment.max_tier}" if tier
                           else f"{label}: unknown tier, add it to orchestra.model_tiers")
        elif assignment.not_the_implementer and _is_same_model(qualified, implementers):
            skipped.append(f"{label}: it wrote the work")
        else:
            reason = router.unusable_profile_reason(effective, profile, model, lead_profile, successor_profile)
            if reason:
                skipped.append(f"{label}: {reason}")
                continue
            return router.Choice(profile.profile_alias, qualified, assignments.tier_of(qualified) or "-",
                                 f"assign {assignment.entry_id}", use.get("effort"))
    return None


def _is_same_model(qualified: str, implementers: Sequence[str]) -> bool:
    provider, family = qualified.split(":")[0], assign.model_family(qualified)
    return any(other.split(":")[0] == provider and assign.model_family(other) == family for other in implementers)


def _earliest_reset(candidates) -> Optional[int]:
    minutes = [window.resets_in_minutes for profile in candidates for window in profile.windows
               if getattr(window, "resets_in_minutes", None) is not None]
    return min(minutes) if minutes else None


def choose_requested(effective: Effective, assignment: assign.Assignment, kind: str, requested: Requested,
                     candidates: Sequence[ProfileUsage], known_aliases: list, lead_profile: Optional[str],
                     successor_profile: Optional[str], skipped: Sequence[str] = (),
                     implementers: Sequence[str] = ()) -> Union[router.Choice, Refusal]:
    """The named account and model as a Choice, or a Refusal that says why not (never another account)
    Unknown alias > not allowed in this run > the usual checks: the ceiling, the review rule, usage-guard go, the lead's reserve
    skipped: why the runtime left profiles out earlier (shown when the named one was among them)
    """
    alias = requested.profile
    if alias not in known_aliases:
        return Refusal("bad_account_request", {"reason": f"usage-guard does not know the profile {alias}; known: "
                                                         f"{', '.join(known_aliases) or 'none'}"})
    refusal = accounts.refusal(effective, alias)
    if refusal:
        return refusal
    profile = next((candidate for candidate in candidates if candidate.profile_alias == alias), None)
    tier = (effective.get("kinds") or {}).get(kind)
    if profile is None:
        left_out = [reason for reason in skipped if reason.startswith(f"{alias}:")]
        return Refusal("no_usable_profile", {"kind": kind, "tier": tier, "skipped": left_out or [f"{alias}: not usable here"]})
    if requested.model and ":" in requested.model and requested.model.partition(":")[0] != profile.provider:
        return Refusal("bad_account_request", {"reason": f"{alias} runs {profile.provider} models, not {requested.model}"})
    if requested.model:
        use = {"profile": alias, "model": requested.model}
        reasons: list = []
        choice = _try_use(effective, dataclasses.replace(assignment, use=(use,), entry_id=REQUESTED_ENTRY_ID), use,
                          [profile], lead_profile, successor_profile, implementers, reasons)
        if choice is None:
            return Refusal("no_usable_profile", {"kind": kind, "tier": tier, "skipped": reasons})
        return dataclasses.replace(choice, reason=f"named with --profile {alias} --model {requested.model}")
    choice = router.choose_profile(effective, kind, [profile], lead_profile, successor_profile, assignment.max_tier)
    if isinstance(choice, Refusal):
        return Refusal(choice.code, {**choice.details, "skipped": [*choice.details.get("skipped", []),
                                                                   f"{alias}: --model <name> names a model yourself"]})
    return dataclasses.replace(choice, reason=f"named with --profile {alias}; {choice.reason}")
