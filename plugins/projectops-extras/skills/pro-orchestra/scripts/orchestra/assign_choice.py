"""The use list of an assignment against what usage-guard reads now: the first entry with room, and why the others not"""
from __future__ import annotations

from typing import Optional, Sequence, Union

from . import assign, router
from .config import Effective
from .refusal import Refusal
from .usage import ProfileUsage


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
