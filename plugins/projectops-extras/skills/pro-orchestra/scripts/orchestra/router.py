"""Router: where a task runs (inline, sub-agent, own session), on which profile and model, and the gates before dispatch
Profile choice order: usable and go > not reserved > expiring window first > cheapest tier > lowest pace
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from . import lead_state, ledger, machine, unlimited
from .config import Effective, user_settings
from .defaults import DEFAULTS, REVIEW_KINDS, TIER_ORDER
from .refusal import Refusal
from .usage import ProfileUsage

# Where a task runs
MODE_INLINE = "inline"      # the lead does it itself
MODE_SUBAGENT = "subagent"  # in-process sub-agent of the current session
MODE_SESSION = "session"    # separate agent session (any runtime with is_separate_session)
# Size of the work, as the lead estimates it
ESTIMATE_SMALL = "small"
ESTIMATE_LARGE = "large"
ESTIMATES = (ESTIMATE_SMALL, ESTIMATE_LARGE)
# Dispatch gates (why a worker must not start now)
GATE_MEMORY_LOW = "memory_low"
GATE_LOAD_HIGH = "load_high"
GATE_DISK_LOW = "disk_low"
GATE_REVIEW_BACKLOG = "review_backlog"
GATE_MAX_WORKERS = "max_workers"
# The lead is at a save point or waits for its successor to take over (lead check records it)
GATE_LEAD_HANDOVER = "lead_handover"
# The five_hour window lasts this long: elapsed share = 1 - minutes to reset / this
FIVE_HOUR_WINDOW_MINUTES = 300
PERCENT_FULL = 100


@dataclass(frozen=True)
class Route:
    """mode: inline | subagent | session; reason is one line for the ledger (route_reason)"""
    mode: str
    reason: str


@dataclass(frozen=True)
class TierModel:
    """A tier and the model it maps to: top > claude:opus is provider claude, model opus"""
    tier: str
    provider: str
    model: str

    @property
    def qualified_name(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass(frozen=True)
class Choice:
    """The profile (alias) a worker should run on, with the model (provider:model), its tier and why
    profile is None only for a sub-agent whose lead profile is unknown: it runs on the lead's account, so only the model is chosen
    """
    profile: Optional[str]
    model: str
    tier: str
    reason: str
    effort: Optional[str] = None  # set by an assign entry; else workers.effort
    is_unlimited: bool = False  # an unlimited profile: model is <agent>:<the agent's own model id>, passed on unchanged


# Inline or worker

def route(effective: Effective, kind: str, estimate: str, is_long: bool, needs_other_account: bool) -> Route:
    """Another account's quota > own session; long run > own session; large > sub-agent; small and short > inline"""
    if estimate not in ESTIMATES:
        raise ValueError(f"estimate must be one of {ESTIMATES}, got {estimate!r}")
    label = _kind_label(effective, kind)
    if needs_other_account:
        return Route(MODE_SESSION, f"{label}: needs another account's quota, so it runs in its own agent session")
    if is_long:
        return Route(MODE_SESSION, f"{label}: long run, so it runs in its own agent session and outlives a lead handoff")
    if estimate == ESTIMATE_LARGE:
        return Route(MODE_SUBAGENT, f"{label}: large but short, so a worker does it and keeps the lead's context small")
    return Route(MODE_INLINE, f"{label}: small and short, so the lead does it inline")


def _kind_label(effective: Effective, kind: str) -> str:
    tier = _kinds_of(effective).get(kind)
    return f"{kind} ({tier} tier)" if tier else kind


# Which profile

def kind_refusal(effective: Effective, kind: str) -> Optional[Refusal]:
    """unknown_kind when the kind is not configured; unknown_tier when its tier is not one of low, mid, top"""
    kinds = _kinds_of(effective)
    if kind not in kinds:
        return Refusal("unknown_kind", {"kind": kind, "kinds": sorted(kinds)})
    if kinds[kind] not in TIER_ORDER:
        return Refusal("unknown_tier", {"kind": kind, "tier": kinds[kind], "tiers": list(TIER_ORDER)})
    return None


def unlimited_refusal(effective: Effective) -> Optional[Refusal]:
    """bad_unlimited_profiles while an unlimited_profiles entry cannot be used: quota would be spent where the owner meant none"""
    _profiles, problems = unlimited.configured(effective)
    # The computer's own list too: a project list replaces it, and a broken entry there would drop that model's limit
    own_problems = unlimited.parsed(user_settings().get(unlimited.UNLIMITED_KEY))[1]
    problems = [*problems, *(problem for problem in own_problems if problem not in problems)]
    return Refusal("bad_unlimited_profiles", {"problems": problems}) if problems else None


def model_names_for_kind(effective: Effective, kind: str) -> list:
    """Model names (the part after the colon) of the kind's tier and every tier above it, cheapest first, no repeats"""
    names: list = []
    for tier_model in _tier_models_for_kind(effective, kind):
        if tier_model.model not in names:
            names.append(tier_model.model)
    return names


def unusable_profile_reason(effective: Effective, profile: ProfileUsage, model: str, lead_profile: Optional[str],
                            successor_profile: Optional[str]) -> Optional[str]:
    """Why this profile must not take a worker on this model now (usage, reserve), or None"""
    if not profile.is_usable:
        return f"usage not readable ({profile.status})"
    if not profile.is_go_for(model):
        return "usage-guard says stop"
    reserved_profiles = {name for name in (lead_profile, successor_profile) if name}
    return _reserved_reason(profile, reserved_profiles, _reserve_line_percent(effective))


def _capped_tier_models(effective: Effective, kind: str, max_tier: Optional[str]) -> list:
    """The kind's tier models that stay within the ceiling; a kind above the ceiling gets the ceiling's tier"""
    if not max_tier:
        return _tier_models_for_kind(effective, kind)
    start = min(_kinds_of(effective).get(kind, max_tier), max_tier, key=TIER_ORDER.index)
    models_by_tier = effective.get("tiers") or {}
    parsed = (_parse_tier_model(tier, models_by_tier.get(tier))
              for tier in TIER_ORDER[TIER_ORDER.index(start):TIER_ORDER.index(max_tier) + 1])
    return [model for model in parsed if model and effective.assignments.is_within(model.qualified_name, max_tier)]


def is_ceiling_empty(effective: Effective, kind: str, max_tier: Optional[str]) -> bool:
    """상한이 이 kind 의 tiers 모델을 하나도 남기지 않는가 (계정 문제가 아니라 설정 문제)"""
    return bool(max_tier) and not _capped_tier_models(effective, kind, max_tier)


def choose_profile(effective: Effective, kind: str, candidates: Sequence[ProfileUsage], lead_profile: Optional[str],
                   successor_profile: Optional[str], max_tier: Optional[str] = None) -> Union[Choice, Refusal]:
    """Best profile for a worker of this kind, or no_usable_profile with the reason each one was skipped
    lead_profile and successor_profile are kept away from workers while reserve.lead is on
    """
    refusal = kind_refusal(effective, kind)
    if refusal:
        return refusal
    tier_models = _capped_tier_models(effective, kind, max_tier)
    reserved_profiles = {profile for profile in (lead_profile, successor_profile) if profile}
    reserve_line = _reserve_line_percent(effective)
    expiring_minutes = effective.get("expiring_first_minutes")
    expiring_min_room = effective.get("expiring_min_room_percent")
    allowed = effective.get("workers.accounts_allowed")
    options: list = []
    skipped: list = []
    for profile in candidates:
        if allowed and profile.profile_alias not in allowed:
            skipped.append(f"{profile.profile_alias}: not in workers.accounts_allowed")
            continue
        serving_tier_model = _cheapest_go_tier_model(profile, tier_models)
        skip_reason = (_unusable_reason(profile, tier_models, serving_tier_model, max_tier)
                       or _reserved_reason(profile, reserved_profiles, reserve_line))
        if skip_reason:
            skipped.append(f"{profile.profile_alias}: {skip_reason}")
            continue
        options.append((profile, serving_tier_model, _is_expiring(profile, expiring_minutes, expiring_min_room)))
    if not options:
        return Refusal("no_usable_profile", {"kind": kind, "tier": _kinds_of(effective)[kind],
                                             "skipped": skipped or ["usage-guard lists no profile"]})
    # Expiring first, then the cheapest tier, then the lowest pace (alias last, so equal profiles order the same every time)
    options.sort(key=lambda option: (not option[2], TIER_ORDER.index(option[1].tier), _pace_sort_value(option[0]),
                                     option[0].profile_alias))
    profile, tier_model, is_expiring = options[0]
    return Choice(profile.profile_alias, tier_model.qualified_name, tier_model.tier,
                  _choice_reason(profile, tier_model, is_expiring, len(options)))


def choose_unlimited(effective: Effective, kind: str, max_tier: Optional[str] = None,
                     can_run: Optional[Callable[[str], bool]] = None,
                     take_seat: Optional[Callable[[unlimited.UnlimitedProfile], Optional[str]]] = None) -> tuple:
    """(Choice or None, why each unlimited profile was skipped): the first configured unlimited profile that serves the
    kind's tier (lowered to max_tier), allowed, runnable (can_run(agent)) and with a free seat (take_seat(profile): why not)
    usage-guard is never asked: no subscription quota
    """
    kind_tier = _kinds_of(effective).get(kind)
    profiles, _problems = unlimited.configured(effective)
    if kind_tier not in TIER_ORDER or not profiles:
        return None, []
    tier = unlimited.serving_tier(kind_tier, max_tier)
    allowed = effective.get("workers.accounts_allowed")
    skipped = []
    for profile in profiles:
        if tier not in profile.tiers:
            skipped.append(f"{profile.alias}: unlimited profile serves {', '.join(profile.tiers)}, not {tier}")
        elif allowed and profile.alias not in allowed:
            skipped.append(f"{profile.alias}: not in workers.accounts_allowed")
        elif can_run is not None and not can_run(profile.agent):
            skipped.append(f"{profile.alias}: this runtime cannot run agent {profile.agent}")
        elif take_seat is not None and (full := take_seat(profile)):
            skipped.append(f"{profile.alias}: {full}")
        else:
            return Choice(profile.alias, profile.qualified_model, tier,
                          f"unlimited profile, no subscription quota ({tier} tier, {profile.qualified_model})",
                          is_unlimited=True), skipped
    return None, skipped


def lead_account_only(profiles: Sequence[ProfileUsage], lead_profile: Optional[str]) -> tuple:
    """(profiles that stay, why the others left) for work inside the lead's session: a sub-agent shares the lead's account
    Applies only when the lead's profile is known and among the profiles; otherwise nothing is dropped
    """
    kept = [profile for profile in profiles if profile.profile_alias == lead_profile]
    if not kept:
        return list(profiles), []
    return kept, [f"{profile.profile_alias}: a sub-agent shares the lead's account ({lead_profile})"
                  for profile in profiles if profile.profile_alias != lead_profile]


def choose_subagent_model(effective: Effective, kind: str, candidates: Sequence[ProfileUsage],
                          lead_profile: Optional[str], successor_profile: Optional[str],
                          max_tier: Optional[str] = None) -> Union[Choice, Refusal]:
    """Model for a sub-agent: it runs on the lead's account, so the profile is the lead's (None when unknown), never another
    Lead's profile among the candidates: its usage decides, as in choose_profile; otherwise the cheapest tier's model, unchecked
    """
    refusal = kind_refusal(effective, kind)
    if refusal:
        return refusal
    if lead_profile and any(profile.profile_alias == lead_profile for profile in candidates):
        only_lead_profile, _ = lead_account_only(candidates, lead_profile)
        return choose_profile(effective, kind, only_lead_profile, lead_profile, successor_profile, max_tier)
    tier_models = _capped_tier_models(effective, kind, max_tier)
    if not tier_models:
        return Refusal("no_usable_profile", {"kind": kind, "tier": _kinds_of(effective)[kind],
                                             "skipped": [_ceiling_reason(max_tier) if max_tier
                                                         else "no model is configured for this tier and above"]})
    cheapest = tier_models[0]
    unchecked_reason = ("the lead's profile is not known" if not lead_profile
                        else f"usage-guard does not list the lead's profile {lead_profile}")
    return Choice(lead_profile, cheapest.qualified_name, cheapest.tier,
                  f"{unchecked_reason}, so go or stop was not checked; cheapest tier model ({cheapest.tier} tier, "
                  f"{cheapest.qualified_name})")


def pace_points(profile: ProfileUsage) -> Optional[float]:
    """five_hour used share minus the share of the window already gone (points; negative = spending slower than time)
    None without a five_hour reading; a missing reset time counts as no time gone
    """
    window = profile.five_hour
    if window is None or window.used_percent is None:
        return None
    return window.used_percent - _elapsed_percent(window.resets_in_minutes)


def _elapsed_percent(minutes_to_reset: Optional[float]) -> float:
    if minutes_to_reset is None:
        return 0.0
    elapsed_share = 1 - minutes_to_reset / FIVE_HOUR_WINDOW_MINUTES
    return min(max(elapsed_share, 0.0), 1.0) * PERCENT_FULL


def _pace_sort_value(profile: ProfileUsage) -> float:
    pace = pace_points(profile)
    return math.inf if pace is None else pace


def _is_expiring(profile: ProfileUsage, expiring_first_minutes, expiring_min_room_percent) -> bool:
    """The five_hour window resets within expiring_first_minutes and still has expiring_min_room_percent points of room"""
    window = profile.five_hour
    if window is None or not _is_number(expiring_first_minutes):
        return False
    if window.resets_in_minutes is None or window.used_percent is None:
        return False
    room_percent = PERCENT_FULL - window.used_percent
    minimum_room = expiring_min_room_percent if _is_number(expiring_min_room_percent) else 0
    return window.resets_in_minutes <= expiring_first_minutes and room_percent > 0 and room_percent >= minimum_room


def _cheapest_go_tier_model(profile: ProfileUsage, tier_models: Sequence[TierModel]) -> Optional[TierModel]:
    """First tier model (cheapest first) of the profile's provider that usage-guard says go for"""
    return next((tier_model for tier_model in tier_models
                 if tier_model.provider == profile.provider and profile.is_go_for(tier_model.model)), None)


def _unusable_reason(profile: ProfileUsage, tier_models: Sequence[TierModel],
                     serving_tier_model: Optional[TierModel], max_tier: Optional[str] = None) -> Optional[str]:
    if not profile.is_usable:
        return f"usage not readable ({profile.status})"
    if serving_tier_model:
        return None
    # 상한이 모델을 모두 걸러낸 경우: provider 탓으로 안내하지 않음
    if max_tier and not tier_models:
        return _ceiling_reason(max_tier)
    if not any(tier_model.provider == profile.provider for tier_model in tier_models):
        return f"provider {profile.provider} serves none of the models of this tier and above"
    return "usage-guard says stop for every model of this tier and above"


def _ceiling_reason(max_tier: str) -> str:
    """상한(max_tier) 안에 드는 tiers 모델이 하나도 없을 때의 사유"""
    return (f"the ceiling {max_tier} leaves no configured model (tiers settings): raise max_tier "
            f"or set tiers.{max_tier} to a {max_tier} model")


def _reserved_reason(profile: ProfileUsage, reserved_profiles: set, reserve_line: Optional[float]) -> Optional[str]:
    """Reserved for the lead: past the line workers may take (an unreadable five_hour counts as past it)"""
    if reserve_line is None or profile.profile_alias not in reserved_profiles:
        return None
    window = profile.five_hour
    if window is None or window.used_percent is None or window.used_percent > reserve_line:
        return f"reserved for the lead (workers may use it up to {reserve_line:g}%)"
    return None


def _reserve_line_percent(effective: Effective) -> Optional[float]:
    """Highest five_hour use a worker may push a reserved profile to: 100 - reserve.lead; None when the reserve is off"""
    reserve = effective.get("reserve.lead")
    return PERCENT_FULL - reserve if _is_number(reserve) else None


def _choice_reason(profile: ProfileUsage, tier_model: TierModel, is_expiring: bool, option_count: int) -> str:
    target = f"{tier_model.tier} tier, {tier_model.qualified_name}"
    window = profile.five_hour
    if is_expiring:
        return (f"expiring first: five_hour {window.used_percent:g}% used, resets in {window.resets_in_minutes:g} min "
                f"({target})")
    if option_count == 1:
        return f"only usable profile ({target})"
    pace = pace_points(profile)
    if pace is None:
        return f"no five_hour reading, so pace unknown ({target})"
    return f"lowest pace: five_hour {window.used_percent:g}% used, pace {pace:+.0f} points ({target})"


# Tiers and models

def _kinds_of(effective: Effective) -> dict:
    kinds = effective.get("kinds")
    return kinds if isinstance(kinds, dict) else {}


def _tier_models_for_kind(effective: Effective, kind: str) -> list:
    """TierModel of the kind's tier and each tier above it, cheapest first; tiers without a provider:model are left out"""
    kind_tier = _kinds_of(effective).get(kind)
    if kind_tier not in TIER_ORDER:
        return []
    models_by_tier = effective.get("tiers")
    models_by_tier = models_by_tier if isinstance(models_by_tier, dict) else {}
    tier_models = (_parse_tier_model(tier, models_by_tier.get(tier)) for tier in TIER_ORDER[TIER_ORDER.index(kind_tier):])
    return [tier_model for tier_model in tier_models if tier_model]


def _parse_tier_model(tier: str, text) -> Optional[TierModel]:
    if not isinstance(text, str):
        return None
    provider, separator, model = text.partition(":")
    provider, model = provider.strip(), model.strip()
    return TierModel(tier, provider, model) if separator and provider and model else None


# Gates

def gates(run: Path, effective: Effective, kind: str, except_task_id: Optional[str] = None,
          is_on_other_machine: bool = False) -> list:
    """Why a worker of this kind must not start now: lead_handover, memory_low, review_backlog, max_workers (empty = go ahead)
    except_task_id: a task being dispatched again does not count as a worker that is still starting up
    """
    task_counts = ledger.status_counts(run)
    reasons = []
    if lead_state.read_state(run):
        reasons.append(GATE_LEAD_HANDOVER)
    # The worker uses the other machine's memory
    if not is_on_other_machine and _is_memory_low(effective, kind):
        reasons.append(GATE_MEMORY_LOW)
    # Held only while another worker runs, so a busy machine slows the run down and never stops it
    if not is_on_other_machine and any(task_counts.get(status, 0) for status in ledger.ACTIVE_STATUSES):
        reasons += _machine_strain(effective, run)
    # A review works the backlog off, so the backlog never holds one back
    if kind not in REVIEW_KINDS and _is_review_backlog_full(effective, task_counts):
        reasons.append(GATE_REVIEW_BACKLOG)
    if _is_worker_cap_reached(effective, task_counts, run, except_task_id):
        reasons.append(GATE_MAX_WORKERS)
    return reasons


def _is_memory_low(effective: Effective, kind: str) -> bool:
    """Free memory is below the kind's minimum; unknown free memory or no minimum never blocks"""
    minimums = effective.get("machine.min_free_mb")
    required_mb = minimums.get(kind, 0) if isinstance(minimums, dict) else 0
    if not _is_number(required_mb) or required_mb <= 0:
        return False
    free_mb = machine.free_memory_mb()
    return free_mb is not None and free_mb < required_mb


def _machine_strain(effective: Effective, run: Path) -> list:
    reasons = []
    max_load = effective.get("machine.max_load_per_core")
    load = machine.load_per_core()
    if _is_number(max_load) and max_load > 0 and load is not None and load > max_load:
        reasons.append(GATE_LOAD_HIGH)
    min_disk = effective.get("machine.min_free_disk_gb")
    free_gb = machine.free_disk_gb(run)
    if _is_number(min_disk) and min_disk > 0 and free_gb is not None and free_gb < min_disk:
        reasons.append(GATE_DISK_LOW)
    return reasons


def _is_review_backlog_full(effective: Effective, task_counts: dict) -> bool:
    """Reported tasks the lead has not verified yet reach review_backlog (0 or unset: no pause)"""
    backlog_limit = effective.get("review_backlog")
    return (_is_number(backlog_limit) and backlog_limit > 0
            and task_counts.get(ledger.STATUS_REPORTED, 0) >= backlog_limit)


def _is_worker_cap_reached(effective: Effective, task_counts: dict, run: Path, except_task_id: Optional[str]) -> bool:
    """Tasks held by a worker, plus workers dispatched within one lease window that have not claimed yet, reach max_workers
    (unset or 0: no cap)
    """
    worker_cap = effective.get("max_workers")
    if not _is_number(worker_cap) or worker_cap <= 0:
        return False
    active_count = sum(task_counts.get(status, 0) for status in ledger.ACTIVE_STATUSES)
    lease_minutes = effective.get("lease_minutes")
    lease_minutes = lease_minutes if _is_number(lease_minutes) else DEFAULTS["lease_minutes"]
    starting_count = ledger.count_pending_dispatches(run, lease_minutes, except_task_id)
    return active_count + starting_count >= worker_cap


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
