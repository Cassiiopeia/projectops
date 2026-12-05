"""State of a lead handover in progress: a save point (waiting for a window) or a successor that has not taken over yet
succession.json in the run folder; new dispatch pauses while a state is set; lead take, lead resume and a lead check that continues clear it
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import store
from .leases import now_text

STATE_FILE_NAME = "succession.json"
# Waiting for a usage window to reset (single mode, or no other profile has room)
STATE_SAVE_POINT = "save_point"
# The lead asked for a successor (or a fresh session) and nobody has run lead take yet
STATE_AWAITING_LEAD = "awaiting_lead"


def read_state(run: Path) -> Optional[dict]:
    """{state, since, action, successor, handoff, resume_after}, or None when no handover is in progress; read under the lock
    resume_after: when the save point's wait ends (None when unknown or not a save point); lead resume is open to anyone after it
    """
    state_path = Path(run) / STATE_FILE_NAME
    # No file, no handover: skips the lock file that a locked read would leave behind in every run folder
    if not state_path.is_file():
        return None
    saved = store.read_json_locked(state_path, {})
    return saved if saved.get("state") else None


def set_state(run: Path, state: str, action: str, successor: Optional[str], handoff_path: Optional[Path],
              resume_after: Optional[str] = None) -> bool:
    """Record the handover; 'since' stays the first time the same state was set
    True when the handover was not in this state before (a repeated lead check is not a new handover)
    """
    state_path = Path(run) / STATE_FILE_NAME
    with store.locked(state_path):
        saved = store.read_json(state_path, {})
        since = saved.get("since") if saved.get("state") == state else None
        store.write_json(state_path, {"state": state, "since": since or now_text(), "action": action,
                                      "successor": successor, "handoff": str(handoff_path) if handoff_path else None,
                                      "resume_after": resume_after})
        return saved.get("state") != state


def clear_state(run: Path) -> Optional[dict]:
    """No handover in progress; returns the state that was set, None when there was none (nothing is written then)"""
    state_path = Path(run) / STATE_FILE_NAME
    if not state_path.is_file():
        return None
    with store.locked(state_path):
        saved = store.read_json(state_path, {})
        if not saved.get("state"):
            return None
        store.write_json(state_path, {"state": None})
        return saved
