"""Lead succession: single or multi mode, the handoff point, the successor under the policy, self-refresh, lead take
lead_check reads usage-guard rows and the config; at a handover it writes handoff.md and records the state (lead_state)
Nothing here opens a session: the answer carries the message for the successor, and the agent starts the session
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Union

from . import lead_state, roster, runtimes, succession_policy as policy, usage
from .brief import cli_command
from .config import Effective
from .defaults import DEFAULTS, LEAD_ROLE_NAME
from .handoff import write_handoff
from .refusal import Refusal

MODE_SINGLE = "single"
MODE_MULTI = "multi"
ACTION_CONTINUE = "continue"
ACTION_HANDOFF = "handoff"
ACTION_SAVE_AND_WAIT = "save_and_wait"
ACTION_REFRESH = "refresh"
ACTION_MANUAL_HANDOFF = "manual_handoff"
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
    handoff_path: Optional[Path] = None
    runtime: Optional[str] = None  # runtime that can open the successor's session
    is_downgrade: bool = False
    lead_used_percent: Optional[float] = None
    notes: tuple = ()


@dataclass(frozen=True)
class Takeover:
    """lead take: the new lead's roster entry, the lead it replaced (None for the first lead or the same agent), the handoff"""
    lead: roster.AgentRef
    previous_lead: Optional[roster.AgentRef]
    handoff_text: str
    handoff_path: Path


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
               lead_model: Optional[str] = None, has_model_data: bool = True) -> Check:
    """Is it time to pass the lead role on? usage first (handoff point), then context size (refresh), else continue
    lead_model: provider:model or a short name (default: the top tier's model); has_model_data: profiles carry usage-guard's per-model go
    At a handover this writes handoff.md and records the state that pauses new dispatch
    """
    run = Path(run)
    lead = policy.lead_of(effective, lead_profile, profiles, lead_model)
    handoff_at, handoff_at_note = _handoff_at(effective)
    notes = [note for note in (handoff_at_note, policy.policy_of(effective)[1], policy.when_exhausted_of(effective)[1]) if note]
    current_mode = _mode_for(len(policy.allowed_profiles(effective, profiles, lead)))
    used_percent = policy.five_hour_used_percent(lead.profile) if lead.profile else None
    situation = _Situation(run, effective, lead, tuple(profiles), current_mode, handoff_at, has_model_data, used_percent,
                           tuple(notes))
    trigger = _usage_trigger(lead, handoff_at, used_percent, has_model_data)
    if trigger:
        return _check_for_usage(situation, trigger)
    refresh_text = refresh_reason(effective, lead_turns, transcript_bytes)
    if refresh_text:
        return _check_for_refresh(situation, refresh_text)
    lead_state.clear_state(run)
    if not (lead.profile and lead.profile.is_usable):
        notes.append("the lead's usage is not readable, so the handoff point was not checked")
    return Check(ACTION_CONTINUE, current_mode, reason="below the handoff point", lead_used_percent=used_percent,
                 notes=tuple(notes))


def _handoff_at(effective: Effective) -> tuple:
    """(percent, note): the setting when it is a number from 1 to 100, else the default and a note"""
    value = effective.get("handoff_at")
    if _is_number(value) and 0 < value <= PERCENT_FULL:
        return value, None
    return DEFAULTS["handoff_at"], f"handoff_at '{value}' is not a number from 1 to {PERCENT_FULL}, so {DEFAULTS['handoff_at']} applies"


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
    if situation.mode == MODE_SINGLE:
        return _save_and_wait(situation, trigger, f"{reason}; only one usable profile under the succession policy", handoff_path)
    chosen = _choose_successor(situation)
    if chosen is None:
        return _save_and_wait(situation, trigger, f"{reason}; no other profile has room", handoff_path)
    successor, is_downgrade = chosen
    return _pass_lead(situation, trigger, reason, successor.profile.profile_alias, successor.target.model, handoff_path,
                      ACTION_HANDOFF, is_downgrade, successor.used_percent)


def _usage_reason(situation: _Situation, trigger: str) -> str:
    lead = situation.lead
    if trigger == TRIGGER_USAGE:
        return f"five_hour {situation.lead_used_percent:g}% used on {lead.alias}, handoff point {situation.handoff_at:g}%"
    return f"usage-guard says stop for {lead.model} on {lead.alias}"


def _choose_successor(situation: _Situation) -> Optional[tuple]:
    """(Successor, is_downgrade): the best profile under the policy; with when_exhausted downgrade, one for a lower model in lead.allow"""
    lead, effective = situation.lead, situation.effective
    ranked = policy.ranked_successors(policy.policy_targets(effective, lead), lead, situation.profiles, situation.handoff_at,
                                      situation.has_model_data)
    if ranked:
        return ranked[0], False
    if policy.when_exhausted_of(effective)[0] != policy.WHEN_EXHAUSTED_DOWNGRADE:
        return None
    lower = policy.ranked_successors(policy.downgrade_targets(effective, lead), lead, situation.profiles, situation.handoff_at,
                                     situation.has_model_data)
    return (lower[0], True) if lower else None


def _save_and_wait(situation: _Situation, trigger: str, reason: str, handoff_path: Path) -> Check:
    """Save point: no new dispatch, workers reach a checkpoint, the usage-guard wait runs until the earliest window reset"""
    allowed = policy.allowed_profiles(situation.effective, situation.profiles, situation.lead)
    soonest = policy.earliest_reset(allowed)
    wait_alias = soonest[0].profile_alias if soonest else situation.lead.alias
    notes = _handover_notes(situation)
    if soonest is None:
        notes.append("no reset time is known for any profile, so the wait runs on the lead's own profile")
    command = wait_command(wait_alias) if wait_alias else None
    reset_text = f" (resets in {soonest[1]:g} min)" if soonest else ""
    message = "\n".join([
        f"Save point ({reason}).",
        "1. Start no new worker (dispatch is paused until the lead check below continues or hands over).",
        "2. Let running workers reach a checkpoint: they heartbeat, then report or save their checkpoint.",
        f"3. handoff.md is saved at {handoff_path}.",
        f"4. Wait for the window{reset_text}: {command}" if command else "4. Wait for a usage window to reset.",
        "5. When the wait answers, run lead check again: it passes the lead on or continues.",
        *([f"Notes: {'; '.join(notes)}"] if notes else [])])
    lead_state.set_state(situation.run, lead_state.STATE_SAVE_POINT, ACTION_SAVE_AND_WAIT, None, handoff_path)
    return Check(ACTION_SAVE_AND_WAIT, situation.mode, trigger, reason, message=message, wait_command=command,
                 handoff_path=handoff_path, lead_used_percent=situation.lead_used_percent, notes=tuple(notes))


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
    message = _handover_message(situation.run, reason, successor_alias, model, handoff_path, runtime is None, notes)
    lead_state.set_state(situation.run, lead_state.STATE_AWAITING_LEAD, action, successor_alias, handoff_path)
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
    """The first detected runtime that can open a separate agent session (Paseo); None in plain Claude Code"""
    return next((runtime for runtime in runtimes.detected() if runtime.is_separate_session), None)


def _handover_message(run: Path, reason: str, successor_alias: Optional[str], model: Optional[str], handoff_path: Path,
                      is_manual: bool, notes: Sequence[str]) -> str:
    """The first text the new lead session gets: take the role, read the handoff, tell the user"""
    orchestra = cli_command()
    profile_flag = f" --profile {_quoted(successor_alias)}" if successor_alias else ""
    where = f"on profile {successor_alias}" if successor_alias else "on the same account as this lead"
    lines = []
    if is_manual:
        lines += [f"No agent runtime here can open a session: open a new session {where} yourself and give it the text below.", ""]
    lines += [
        f"You are the new lead of orchestra run {run.name}. The previous lead hands over ({reason}).",
        f"1. First command, before anything else: {orchestra} lead take --run {run.name}{profile_flag}",
        "   (it reads your agent id and session id from PASEO_AGENT_ID and CLAUDE_CODE_SESSION_ID; "
        "pass --agent-id and --session when your runtime shows other ids)",
        f"2. It prints the handoff (also saved in {handoff_path}). Read it, then run {orchestra} status --run {run.name} "
        "for the live state.",
        "3. From then on you are the lead: answer the user and show them the notice lead take prints. "
        "Send nothing back to the previous lead.",
    ]
    if model:
        lines.append(f"4. Work on the model {model}.")
    if notes:
        lines.append(f"Notes: {'; '.join(notes)}")
    return "\n".join(lines)


def wait_command(profile_alias: str) -> str:
    """usage-guard wait for one profile: sleeps until it is free, then answers once (needs no other session)"""
    cli_path = usage.find_usage_cli()
    if cli_path is None:
        return f"{usage.USAGE_CLI_FILE_NAME} wait --profile {_quoted(profile_alias)}"
    return f"{_quoted(sys.executable)} {_quoted(str(cli_path))} wait --profile {_quoted(profile_alias)}"


def _quoted(text: str) -> str:
    """One command-line word, quoted for this OS's shell"""
    return subprocess.list2cmdline([text]) if os.name == "nt" else shlex.quote(text)


# Lead take

def take(run: Path, agent_id: str, runtime: Optional[str], profile: Optional[str],
         session_id: Optional[str]) -> Union[Takeover, Refusal]:
    """The caller becomes the lead (the previous lead moves to the role's history) > the pause ends > handoff.md is rewritten and read
    The rewrite makes the file current (the ledger may have moved since the old lead saved it); a runtime or profile left out keeps
    what the roster already knows for that agent
    """
    run = Path(run)
    known = roster.agent_by_id(run, agent_id) if isinstance(agent_id, str) else None
    previous = roster.who(run, LEAD_ROLE_NAME)
    outcome = roster.set_role(run, LEAD_ROLE_NAME, agent_id, runtime or (known.runtime if known else None),
                              profile or (known.profile if known else None), session_id)
    if isinstance(outcome, Refusal):
        return outcome
    lead_state.clear_state(run)
    is_replacement = previous is not None and previous.agent_id != agent_id
    handoff_path = write_handoff(run)
    return Takeover(outcome, previous if is_replacement else None, handoff_path.read_text(encoding="utf-8"), handoff_path)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
