"""What the lead knows but the ledger does not: why something was decided, what was promised, what the user waits for
notes.json in the run folder; written with lead note, shown to the next lead by lead take
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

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
# Length of one open user request where it is listed (status, close)
REQUEST_LINE_MAX_CHARACTERS = 120
# What the user asked for and has not got yet: shown in status, and close asks before dropping them
USER_REQUEST_KINDS = (KIND_PROMISED, KIND_WAITING)
# Entry that closes an earlier note; nothing is rewritten
KIND_DONE = "done"


def path_of(run: Path) -> Path:
    return Path(run) / NOTES_FILE_NAME


def add(run: Path, kind: str, text: str, task_id: Optional[str] = None, issue: Optional[str] = None) -> Union[str, Refusal]:
    """The new note's id, or bad_note_kind / bad_text / text_too_long / sensitive_text"""
    if kind not in NOTE_KINDS:
        return Refusal("bad_note_kind", {"kind": kind, "kinds": list(NOTE_KINDS)})
    refusal = journal.text_refusal(text, NOTE_MAX_CHARACTERS)
    links = {key: value for key, value in (("task", task_id), ("issue", issue)) if value}
    return refusal or journal.append(path_of(run), "n", {"kind": kind, "text": text.strip(), **links})


def mark_done(run: Path, note_id: str, proof: Optional[str] = None) -> Optional[Refusal]:
    """None when the open note is closed now; unknown_note, or the refusal of the proof text"""
    if note_id not in {note.get("id") for note in all_notes(run)}:
        return Refusal("unknown_note", {"note_id": note_id})
    refusal = journal.text_refusal(proof, NOTE_MAX_CHARACTERS) if proof else None
    if refusal:
        return refusal
    journal.append(path_of(run), "d", {"kind": KIND_DONE, "note": note_id, **({"proof": proof.strip()} if proof else {})})
    return None


def all_notes(run: Path) -> list:
    """The open notes, oldest first: a note marked done is left out"""
    entries = journal.entries(path_of(run))
    done_ids = {entry.get("note") for entry in entries if entry.get("kind") == KIND_DONE}
    return [entry for entry in entries if entry.get("kind") != KIND_DONE and entry.get("id") not in done_ids]


def link_text(note: dict) -> str:
    """' (t3, https://…)' for a note tied to a task or an issue, else empty"""
    links = [note[key] for key in ("task", "issue") if note.get(key)]
    return f" ({', '.join(links)})" if links else ""


def open_requests(run: Path) -> list:
    return [note for note in all_notes(run) if note.get("kind") in USER_REQUEST_KINDS]


def done_count(run: Path) -> int:
    return sum(1 for entry in journal.entries(path_of(run)) if entry.get("kind") == KIND_DONE)
