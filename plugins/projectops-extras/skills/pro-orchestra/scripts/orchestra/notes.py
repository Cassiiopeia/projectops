"""What the lead knows but the ledger does not: why something was decided, what was promised, what the user waits for
notes.json in the run folder; written with lead note, shown to the next lead by lead take
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from . import journal
from .refusal import Refusal

NOTES_FILE_NAME = "notes.json"
# decided (because), promised, watch (out for), waiting (the user waits for this)
KIND_DECIDED = "decided"
KIND_PROMISED = "promised"
KIND_WATCH = "watch"
KIND_WAITING = "waiting"
NOTE_KINDS = (KIND_DECIDED, KIND_PROMISED, KIND_WATCH, KIND_WAITING)
NOTE_MAX_CHARACTERS = 500


def path_of(run: Path) -> Path:
    return Path(run) / NOTES_FILE_NAME


def add(run: Path, kind: str, text: str) -> Union[str, Refusal]:
    """The new note's id, or bad_note_kind / bad_text / text_too_long / sensitive_text"""
    if kind not in NOTE_KINDS:
        return Refusal("bad_note_kind", {"kind": kind, "kinds": list(NOTE_KINDS)})
    refusal = journal.text_refusal(text, NOTE_MAX_CHARACTERS)
    return refusal or journal.append(path_of(run), "n", {"kind": kind, "text": text.strip()})


def all_notes(run: Path) -> list:
    return journal.entries(path_of(run))
