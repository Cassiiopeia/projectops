"""The watcher passes the lead on at the handoff point, while the old lead still has room and without waiting for its turn

One successor per lead term (successor_claim), decided under the seat lock that lead check and lead take hold too.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from . import lead_state, seat, successor, successor_claim
from .handoff import write_handoff
from .leases import minutes_since

# A lead check that asked for a successor gets this long to open it before the watcher does
LEAD_OWN_START_MINUTES = 10
ACTION_BY_WATCHER = "watcher_handoff"


def start(run: Path, root, effective, lead, chosen: Optional[tuple] = None,
          must_verify_account: bool = False) -> Optional[tuple]:
    """(alias, agent id or None, problem or None); None when nothing is to be done now"""
    chosen = chosen or successor.choose(effective, lead, is_lead_seat=True)
    if chosen is None:
        return None, None, "no allowed account has room"
    alias = chosen[0]
    with seat.locked(run):
        holder = seat.holder_entry(run)
        if not holder or holder["agent_id"] != lead.agent_id or successor_claim.pending(run) or _is_lead_starting_one(run):
            return None
        claim = {"term": seat.term_of(holder), "at": time.time(), "alias": alias, "agent_id": None,
                 "must_verify_account": must_verify_account}
        # Claim and named successor go in before the session opens, so its lead take is accepted and no second one starts
        successor_claim.save(run, claim)
        lead_state.set_state(run, lead_state.STATE_AWAITING_LEAD, ACTION_BY_WATCHER, alias, write_handoff(run))
    # Outside the lock: opening a session takes long, and the new session needs the lock for lead take
    agent_id, _, problem = successor.start(run, root, effective, lead, "lead", None, chosen=chosen, is_lead_stopped=False)
    with seat.locked(run):
        if agent_id is None:
            successor_claim.save(run, None)
            lead_state.clear_state(run)
        elif successor_claim.pending(run):
            successor_claim.save(run, {**claim, "agent_id": agent_id})
    return alias, agent_id, problem


def cancel(run: Path, agent_id: str) -> None:
    """The successor cannot take the term: its claim and name are dropped, so the next look starts another"""
    with seat.locked(run):
        claim = successor_claim.pending(run)
        if claim and claim.get("agent_id") == agent_id:
            successor_claim.save(run, None)
            lead_state.clear_state(run)


def _is_lead_starting_one(run: Path) -> bool:
    state = lead_state.read_state(run)
    if not state or state["state"] != lead_state.STATE_AWAITING_LEAD:
        return False
    waited = minutes_since(state.get("since"))
    return waited is not None and waited < LEAD_OWN_START_MINUTES
