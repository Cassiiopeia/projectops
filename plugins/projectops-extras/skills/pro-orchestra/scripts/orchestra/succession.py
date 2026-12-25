"""Lead succession: single or multi mode, the handoff point, the successor under the policy, self-refresh, lead take
lead_check reads usage-guard rows and the config; at a handover it writes handoff.md and records the state (lead_state)
Nothing here opens a session: the answer carries the message for the successor, and the agent starts the session
"""
from __future__ import annotations

from datetime import datetime, timedelta
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Union

from . import handoff_points, handover_metrics, handover_rules, lead_state, limit_signals, roster, runtimes, seat, succession_policy as policy, successor_claim, usage
from .config import Effective
from .defaults import DEFAULTS, LEAD_ROLE_NAME
from .handoff import write_handoff
from .handover_message import resume_command as resume_schedule, successor_message, wait_command
from .leases import lease_end_text
from .refusal import Refusal

MODE_SINGLE = "single"
MODE_MULTI = "multi"
ACTION_CONTINUE = "continue"
ACTION_HANDOFF = "handoff"
ACTION_SAVE_AND_WAIT = "save_and_wait"
ACTION_REFRESH = "refresh"
ACTION_MANUAL_HANDOFF = "manual_handoff"
# The watcher opened the successor already: the lead starts none
ACTION_SUCCESSOR_STARTED = "successor_started"
# Why the lead hands over: its five_hour use reached handoff_at, usage-guard says stop for its model, or its context is large
TRIGGER_USAGE = "usage"
TRIGGER_USAGE_GUARD_STOP = "usage_guard_stop"
TRIGGER_REFRESH = "refresh"
# Two usable profiles are what multi mode needs
MIN_PROFILES_FOR_MULTI = 2
PERCENT_FULL = 100


@dataclass(frozen=True)
class Check:
    """The answer of lead_check: action (continue | handoff | save_and_wait | refresh | manual_handoff) and what it needs
    message: the text for the successor, or the lead's own steps for save_and_wait; wait_command: the usage-guard wait to run
    """
    action: str
    mode: str
    trigger: Optional[str] = None
    reason: str = ""
    successor: Optional[str] = None  # profile alias of the next lead (the lead's own for a refresh)
    model: Optional[str] = None  # short model name the successor runs
    message: Optional[str] = None
    wait_command: Optional[str] = None
    resume_command: Optional[str] = None  # scheduler command that wakes the lead after the reset; None when the runtime has none
    handoff_path: Optional[Path] = None
    runtime: Optional[str] = None  # runtime that can open the successor's session
    is_downgrade: bool = False
    lead_used_percent: Optional[float] = None
    notes: tuple = ()


@dataclass(frozen=True)
class Takeover:
    """lead take: the new lead's roster entry, the lead it replaced (None for the first lead or the same agent), the handoff,
    and the term the new lead holds
    """
    lead: roster.AgentRef
    previous_lead: Optional[roster.AgentRef]
    handoff_text: str
    handoff_path: Path
    term: int


@dataclass(frozen=True)
class _Situation:
    """What one lead_check works from"""
    run: Path
    effective: Effective
    lead: policy.Lead
    profiles: tuple
    mode: str
    handoff_at: float
    has_model_data: bool
    lead_used_percent: Optional[float]
    notes: tuple
    repo_root: Optional[Path] = None  # the folder the successor's message names


# Mode

def mode(effective: Effective, profiles: Sequence[usage.ProfileUsage], lead_profile: Optional[str] = None,
         lead_model: Optional[str] = None) -> str:
    """single: one usable profile the policy allows (no second account, so no successor); multi: two or more
    usable = readable usage (logged in); lead_profile and lead_model let the policy compare against the lead
    """
    lead = policy.lead_of(effective, lead_profile, profiles, lead_model)
    return _mode_for(len(policy.allowed_profiles(effective, profiles, lead)))


def _mode_for(allowed_profile_count: int) -> str:
    return MODE_MULTI if allowed_profile_count >= MIN_PROFILES_FOR_MULTI else MODE_SINGLE


# Lead check

def lead_check(run: Path, effective: Effective, lead_profile: Optional[str], profiles: Sequence[usage.ProfileUsage],
               lead_turns: Optional[float] = None, transcript_bytes: Optional[float] = None,
               lead_model: Optional[str] = None, has_model_data: bool = True, repo_root: Optional[Path] = None) -> Check:
    """Is it time to pass the lead role on? usage first (handoff point), then context size (refresh), else continue
    lead_model: provider:model or a short name (default: the top tier's model); has_model_data: profiles carry usage-guard's per-model go
    At a handover this writes handoff.md and records the state that pauses new dispatch
    """
    run = Path(run)
    lead = policy.lead_of(effective, lead_profile, profiles, lead_model)
    profile = lead.profile
    handoff_at, handoff_at_note = handoff_points.point_of(
        effective, lead.alias, lead.provider, profile.plan if profile else None)
    notes = [note for note in (handoff_at_note, policy.policy_of(effective)[1], policy.when_exhausted_of(effective)[1],
                               policy.unknown_model_note(effective, lead)) if note]
    current_mode = _mode_for(len(policy.allowed_profiles(effective, profiles, lead)))
    used_percent = policy.five_hour_used_percent(lead.profile) if lead.profile else None
    situation = _Situation(run, effective, lead, tuple(profiles), current_mode, handoff_at, has_model_data, used_percent, tuple(notes),
                           repo_root)
    claim = successor_claim.pending(run)
    if claim:
        return Check(ACTION_SUCCESSOR_STARTED, current_mode, TRIGGER_USAGE, "the watcher started the successor",
                     claim["alias"], lead_used_percent=used_percent, notes=tuple(notes))
    trigger = _usage_trigger(lead, handoff_at, used_percent, has_model_data)
    if not trigger and used_percent is not None and handoff_points.is_due(
            effective, used_percent, limit_signals.saved_minutes_left(lead.alias), handoff_at):
        trigger = TRIGGER_USAGE
    if trigger:
        return _check_for_usage(situation, trigger)
    refresh_text = refresh_reason(effective, lead_turns, transcript_bytes)
    if refresh_text:
        return _check_for_refresh(situation, refresh_text)
    if lead_state.clear_state(run):
        handover_metrics.record_resume(run, "lead_check")
    if not (lead.profile and lead.profile.is_usable):
        notes.append("the lead's usage is not readable, so the handoff point was not checked")
    return Check(ACTION_CONTINUE, current_mode, reason="below the handoff point", lead_used_percent=used_percent,
                 notes=tuple(notes))


def _usage_trigger(lead: policy.Lead, handoff_at: float, used_percent: Optional[float], has_model_data: bool) -> Optional[str]:
    """usage when five_hour reached handoff_at; usage_guard_stop when pick does not list the lead's profile for the lead's own model
    An assumed model never stops the lead: usage-guard's answer for it may not be about what the lead runs
    """
    if lead.profile is None or not lead.profile.is_usable:
        return None
    if used_percent is not None and used_percent >= handoff_at:
        return TRIGGER_USAGE
    if has_model_data and lead.is_model_explicit and lead.model and not lead.profile.is_go_for(lead.model):
        return TRIGGER_USAGE_GUARD_STOP
    return None


def refresh_reason(effective: Effective, lead_turns, transcript_bytes) -> Optional[str]:
    """Why the lead's context counts as large: turns or transcript bytes reached refresh_after; None when neither did"""
    limits = effective.get("refresh_after")
    limits = limits if isinstance(limits, dict) else {}
    for name, value, limit in (("turns", lead_turns, limits.get("turns")), ("transcript bytes", transcript_bytes, limits.get("bytes"))):
        if _is_number(value) and _is_number(limit) and limit > 0 and value >= limit:
            return f"the lead's context is large: {name} {value:g} reached {limit:g}"
    return None


# Handover by usage

def _check_for_usage(situation: _Situation, trigger: str) -> Check:
    """Usage handoff: save handoff.md > single mode or nobody with room: save point and wait > else pass the lead on"""
    reason = _usage_reason(situation, trigger)
    handoff_path = write_handoff(situation.run)
    # Triggered by speed alone, below its own point: with nobody to pass to, the room left is still used
    is_below_point = trigger == TRIGGER_USAGE and situation.lead_used_percent < situation.handoff_at
    if is_below_point and (situation.mode == MODE_SINGLE or _choose_successor(situation) is None):
        return _keep_leading(situation, trigger, f"{reason}; no other profile has more room", handoff_path)
    if situation.mode == MODE_SINGLE:
        return _save_and_wait(situation, trigger, f"{reason}; only one usable profile under the succession policy", handoff_path)
    chosen = _choose_successor(situation)
    if chosen is None:
        return _save_and_wait(situation, trigger, f"{reason}; no other profile has room", handoff_path)
    successor, is_downgrade = chosen
    return _pass_lead(situation, trigger, reason, successor.profile.profile_alias, successor.target.model, handoff_path,
                      ACTION_HANDOFF, is_downgrade, successor.used_percent)


def _keep_leading(situation: _Situation, trigger: str, reason: str, handoff_path: Path) -> Check:
    """Nobody to pass the lead to and the lead is below its handoff point: dispatch stays open, the lead prepares a handover"""
    allowed = policy.allowed_profiles(situation.effective, situation.profiles, situation.lead)
    soonest = policy.earliest_reset(allowed)
    reset_text = "unknown"
    if soonest:
        moment = datetime.now().astimezone() + timedelta(minutes=soonest[1])
        reset_text = f"{soonest[0].profile_alias} at {moment:%H:%M} (in {soonest[1]:g} min)"
    message = "\n".join([
        f"Keep leading ({reason}).",
        f"1. Record the handover now: handoff.md is at {handoff_path}; add what only you know with lead note.",
        "2. Have workers save in small units: a heartbeat with the next step, commits, checkpoints.",
        "3. Go on leading and run lead check again at the next lead step.",
        f"Earliest window reset: {reset_text}."])
    if lead_state.clear_state(situation.run):
        handover_metrics.record_resume(situation.run, "lead_check")
    return Check(ACTION_CONTINUE, situation.mode, trigger, reason, message=message, handoff_path=handoff_path,
                 lead_used_percent=situation.lead_used_percent, notes=tuple(situation.notes))


def _usage_reason(situation: _Situation, trigger: str) -> str:
    lead = situation.lead
    if trigger == TRIGGER_USAGE:
        return f"five_hour {situation.lead_used_percent:g}% used on {lead.alias}, handoff point {situation.handoff_at:g}%"
    return f"usage-guard says stop for {lead.model} on {lead.alias}"


def _choose_successor(situation: _Situation) -> Optional[tuple]:
    """(Successor, is_downgrade): the best profile under the policy; with when_exhausted downgrade, one for a lower model in lead.allow"""
    lead, effective = situation.lead, situation.effective
    ranked = policy.ranked_successors(policy.policy_targets(effective, lead), lead, situation.profiles, effective,
                                      situation.has_model_data, is_lead_seat=True)
    if ranked:
        return ranked[0], False
    if policy.when_exhausted_of(effective)[0] != policy.WHEN_EXHAUSTED_DOWNGRADE:
        return None
    lower = policy.ranked_successors(policy.downgrade_targets(effective, lead), lead, situation.profiles, effective,
                                     situation.has_model_data, is_lead_seat=True)
    return (lower[0], True) if lower else None


def _provider_of(situation: _Situation, alias: str) -> Optional[str]:
    row = next((profile for profile in situation.profiles if profile.profile_alias == alias), None)
    return row.provider if row else situation.lead.provider


def _save_and_wait(situation: _Situation, trigger: str, reason: str, handoff_path: Path) -> Check:
    """Save point: no new dispatch, workers reach a checkpoint, the usage-guard wait runs until the earliest window reset"""
    allowed = policy.allowed_profiles(situation.effective, situation.profiles, situation.lead)
    soonest = policy.earliest_reset(allowed)
    wait_alias = soonest[0].profile_alias if soonest else situation.lead.alias
    notes = _handover_notes(situation)
    if soonest is None:
        notes.append("no reset time is known for any profile, so the wait runs on the lead's own profile")
    command = wait_command(wait_alias) if wait_alias else None
    resume_command = resume_schedule(situation.run, wait_alias, _provider_of(situation, wait_alias)) if wait_alias else None
    reset_text = f" (resets in {soonest[1]:g} min)" if soonest else ""
    message = "\n".join([
        f"Save point ({reason}).",
        "1. Start no new worker (dispatch is paused until the lead check below continues or hands over).",
        "2. Let running workers reach a checkpoint: they heartbeat, then report or save their checkpoint.",
        f"3. handoff.md is saved at {handoff_path}.",
        f"4. Wait for the window{reset_text}: {command}" if command else "4. Wait for a usage window to reset.",
        "5. When the wait answers, run lead check again: it passes the lead on or continues.",
        *([f"6. To continue on its own when the window resets, even if this session is gone, arm the schedule: {resume_command}"]
          if resume_command else []),
        *([f"Notes: {'; '.join(notes)}"] if notes else [])])
    # The wait ends at the earliest reset: from then on anyone may end the pause (lead resume) if lead check cannot
    resume_after = lease_end_text(soonest[1]) if soonest else None
    lead_state.set_state(situation.run, lead_state.STATE_SAVE_POINT, ACTION_SAVE_AND_WAIT, None, handoff_path, resume_after)
    return Check(ACTION_SAVE_AND_WAIT, situation.mode, trigger, reason, message=message, wait_command=command,
                 resume_command=resume_command, handoff_path=handoff_path, lead_used_percent=situation.lead_used_percent, notes=tuple(notes))


# Handover by context size

def _check_for_refresh(situation: _Situation, reason: str) -> Check:
    """Self-refresh: a fresh session on the lead's own profile takes over (replaces compaction)"""
    handoff_path = write_handoff(situation.run)
    # An assumed model is not told to the fresh session: the lead may run another one
    model = situation.lead.model if situation.lead.is_model_explicit else None
    return _pass_lead(situation, TRIGGER_REFRESH, reason, situation.lead.alias, model, handoff_path, ACTION_REFRESH, False, None)


# Passing the lead on

def _pass_lead(situation: _Situation, trigger: str, reason: str, successor_alias: Optional[str], model: Optional[str],
               handoff_path: Path, action_with_runtime: str, is_downgrade: bool, successor_used_percent: Optional[float]) -> Check:
    """The successor's message and the state; without a runtime that opens sessions the action is manual_handoff"""
    runtime = session_runtime()
    action = action_with_runtime if runtime else ACTION_MANUAL_HANDOFF
    notes = _handover_notes(situation)
    if not situation.has_model_data:
        notes.append("usage-guard gave no per-model answer, so the successor's access to the model was not checked")
    if successor_alias and trigger != TRIGGER_REFRESH and successor_used_percent is None:
        notes.append(f"the five_hour use of {successor_alias} is not readable, so its room is unknown")
    message = successor_message(situation.run, reason, successor_alias, model, handoff_path, runtime is None, notes, situation.repo_root,
                                provider=_provider_of(situation, successor_alias))
    if lead_state.set_state(situation.run, lead_state.STATE_AWAITING_LEAD, action, successor_alias, handoff_path):
        handover_metrics.record_handover(situation.run, trigger == TRIGGER_REFRESH, trigger, action, successor_alias, model, runtime)
    return Check(action, situation.mode, trigger, reason, successor_alias, model, message, handoff_path=handoff_path,
                 runtime=runtime.name if runtime else None, is_downgrade=is_downgrade,
                 lead_used_percent=situation.lead_used_percent, notes=tuple(notes))


def _handover_notes(situation: _Situation) -> list:
    """Setting problems, plus a reminder when the model the policy compares against was only assumed"""
    notes = list(situation.notes)
    if not situation.lead.is_model_explicit:
        notes.append(f"the lead's model was not named, so {situation.lead.model or 'none'} is assumed (the top tier); "
                     "pass --model to name it")
    return notes


def session_runtime() -> Optional[runtimes.Runtime]:
    """The first detected runtime that can open a separate agent session; None when only in-process runtimes are detected"""
    return next((runtime for runtime in runtimes.detected() if runtime.is_separate_session), None)


# Lead take

def take(run: Path, agent_id: str, runtime: Optional[str], profile: Optional[str], session_id: Optional[str],
         is_forced: bool = False, reason: Optional[str] = None,
         lease_minutes: float = DEFAULTS["lease_minutes"]) -> Union[Takeover, Refusal]:
    """The caller becomes the lead (the previous lead moves to the role's history) > the pause ends > handoff.md is rewritten and read
    Only the successor a handover names may take it (not_successor); is_forced skips that check. The rewrite makes the file current
    (the ledger may have moved since the old lead saved it); a runtime or profile left out keeps what the roster knows for that agent
    Forcing out a lead seen within its lease needs a reason (lead_alive), which is kept in the roster
    Runs under the seat lock; lead_changed when another session became the lead while this one waited for it
    """
    run = Path(run)
    term_seen = seat.term_of(seat.holder_entry(run))
    with seat.locked(run):
        if seat.term_of(seat.holder_entry(run)) != term_seen:
            return Refusal("lead_changed", {"lead": seat.holder_entry(run)["agent_id"]})
        holder = seat.holder_entry(run)
        is_displacing = bool(holder) and agent_id not in (holder["agent_id"], holder.get("session_id"))
        if is_forced and is_displacing and not reason and seat.is_alive(holder, lease_minutes):
            return Refusal("lead_alive", {"lead": holder["agent_id"], "since": holder.get("since"),
                                          "seen_at": holder.get("seen_at") or holder.get("since")})
        taken = _take_seat(run, agent_id, runtime, profile, session_id, is_forced)
        if reason and is_displacing and not isinstance(taken, Refusal):
            roster.note_replacement(run, LEAD_ROLE_NAME, reason)
        return taken


def _take_seat(run: Path, agent_id: str, runtime: Optional[str], profile: Optional[str], session_id: Optional[str],
               is_forced: bool) -> Union[Takeover, Refusal]:
    known = roster.agent_by_id(run, agent_id) if isinstance(agent_id, str) else None
    caller_profile = profile or (known.profile if known else None)
    refusal = None if is_forced else handover_rules.takeover_refusal(run, agent_id, caller_profile)
    if refusal:
        return refusal
    previous = roster.who(run, LEAD_ROLE_NAME)
    outcome = roster.set_role(run, LEAD_ROLE_NAME, agent_id, runtime or (known.runtime if known else None), caller_profile, session_id)
    if isinstance(outcome, Refusal):
        return outcome
    lead_state.clear_state(run)
    is_replacement = previous is not None and previous.agent_id != agent_id
    handoff_path = write_handoff(run)
    return Takeover(outcome, previous if is_replacement else None, handoff_path.read_text(encoding="utf-8"), handoff_path,
                    seat.term_of(seat.holder_entry(run)))


def resume(run: Path, caller_id: Optional[str]) -> Union[Optional[dict], Refusal]:
    """End the handover pause without a lead check: the lead any time, anyone once the recorded wait time has passed
    Returns the state that was cleared (None when no handover was recorded); resume_not_allowed otherwise
    """
    run = Path(run)
    refusal = handover_rules.resume_refusal(run, caller_id)
    cleared = None if refusal else lead_state.clear_state(run)
    if cleared:
        handover_metrics.record_resume(run, "lead_resume")
    return refusal or cleared


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
