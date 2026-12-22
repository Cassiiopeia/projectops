"""One successor at a time: the record of a successor the watcher started for the current lead term

Kept in the run's watcher.json. lead take raises the term, so a claim ends by itself once the successor leads.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from . import seat, store

# Same file the watcher keeps its own notes in
CLAIM_FILE_NAME = "watcher.json"
CLAIM_KEY = "successor_pending"
# A successor that has not run lead take within this long is taken for lost, and another may be started
CLAIM_SECONDS = 30 * 60


def _path(run: Path) -> Path:
    return Path(run) / CLAIM_FILE_NAME


def pending(run: Path) -> Optional[dict]:
    """{term, at, alias, agent_id} while a successor of the current lead is still expected, else None"""
    claim = store.read_json(_path(run), {}).get(CLAIM_KEY)
    if not claim or claim.get("term") != seat.term_of(seat.holder_entry(run)):
        return None
    return claim if time.time() - claim.get("at", 0) < CLAIM_SECONDS else None


def save(run: Path, claim: Optional[dict]) -> None:
    """None drops the claim"""
    path = _path(run)
    with store.locked(path):
        state = store.read_json(path, {})
        state.pop(CLAIM_KEY, None)
        if claim:
            state[CLAIM_KEY] = claim
        store.write_json(path, state, 0o600)
