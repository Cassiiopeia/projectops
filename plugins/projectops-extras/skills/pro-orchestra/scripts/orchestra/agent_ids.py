"""The short form of an agent id (the first 7 or 8 characters) > the full id of the listed session
Resolved at the input (main) and when the ledger and roster are read: activity checks look sessions up by the full id
"""
from __future__ import annotations

import re
import time
from typing import Optional

from . import runtimes
from .refusal import Refusal

SHORT_ID_PATTERN = re.compile(r"[0-9a-f]{7,8}\Z")
# Arguments that name an existing agent; `session` is dispatch --session
ID_ARGUMENTS = ("agent_id", "session")
CANDIDATES_SHOWN = 5
# The watcher lives for days: a listing this old is read again, so sessions started since are found
LISTING_SECONDS = 60
_listing: list = []  # [(read at, ids or None)]


def _listed_ids() -> Optional[frozenset]:
    """Session ids the runtimes of this computer list, reused for LISTING_SECONDS; None when none could be read"""
    if not _listing or time.monotonic() - _listing[0][0] >= LISTING_SECONDS:
        _listing[:] = [(time.monotonic(), _read_ids())]
    return _listing[0][1]


def _read_ids() -> Optional[frozenset]:
    found: set = set()
    is_read = False
    for runtime in runtimes.detected():
        states = runtime.live_states()
        if states is not None:
            is_read = True
            found.update(key for key in states if key)
    return frozenset(found) if is_read else None


def _matches(value) -> Optional[list]:
    """Full ids that start with a short id; None when the value is not a short id or nothing can be listed"""
    if not isinstance(value, str) or not SHORT_ID_PATTERN.match(value):
        return None
    listed = _listed_ids()
    return None if listed is None else sorted(full for full in listed if full.startswith(value) and full != value)


def expand(value):
    """The full id of a stored short one; unchanged when it is not exactly one session"""
    found = _matches(value)
    return found[0] if found and len(found) == 1 else value


def resolve_arguments(args) -> Optional[Refusal]:
    """Replaces short ids in the parsed arguments; a short id of no session, or of several, is refused"""
    for name in ID_ARGUMENTS:
        value = getattr(args, name, None)
        found = _matches(value)
        if found is None or value in (_listed_ids() or ()):
            continue
        if len(found) != 1:
            return Refusal("agent_id_ambiguous" if found else "session_not_found",
                           {"given": value, "candidates": found[:CANDIDATES_SHOWN]})
        setattr(args, name, found[0])
    return None
