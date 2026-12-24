"""Every message a worker sends to the lead, kept until a lead says it was handled
inbox.json in the run folder; lead inbox lists the unhandled ones and lead inbox ack closes them. Printing one does not
close it: a lead that dies right after lead take loses nothing
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import journal
from .leases import now_text
from .refusal import Refusal

INBOX_FILE_NAME = "inbox.json"
MESSAGE_MAX_CHARACTERS = 4000


def path_of(run: Path) -> Path:
    return Path(run) / INBOX_FILE_NAME


def text_refusal(text: str) -> Optional[Refusal]:
    return journal.text_refusal(text, MESSAGE_MAX_CHARACTERS)


def add(run: Path, sender_role: str, kind: str, task_id: Optional[str], text: str) -> str:
    # A question keeps when it was answered: only such entries are counted as waiting time
    answer_field = {"answered_at": None} if kind == "question" else {}
    return journal.append(path_of(run), "m", {"from": sender_role, "kind": kind, "task": task_id, "text": text,
                                              "handled_at": None, **answer_field})


def entries(run: Path) -> list:
    return journal.entries(path_of(run))


def unhandled(run: Path) -> list:
    return [entry for entry in entries(run) if not entry.get("handled_at")]


def note_answered(run: Path, task_id: str) -> None:
    """The lead answered: the task's open questions stop counting as waiting (they stay until the lead acks them)"""
    def mark(current: list) -> None:
        for entry in current:
            if entry.get("kind") == "question" and entry.get("task") == task_id and not entry.get("answered_at"):
                entry["answered_at"] = now_text()

    if path_of(run).is_file():
        journal.change(path_of(run), mark)


def handle_reports(run: Path, task_ids: set) -> list:
    """Reports of tasks the lead has accepted or closed are done with; a question or any other kind stays"""
    done = [entry["id"] for entry in unhandled(run) if entry.get("kind") == "report" and entry.get("task") in task_ids]
    return acknowledge(run, done) if done else []


def acknowledge(run: Path, entry_ids: list) -> list:
    """The ids that were marked handled now; unknown and already handled ids are left out"""
    def mark(current: list) -> list:
        marked = []
        for entry in current:
            if entry.get("id") in entry_ids and not entry.get("handled_at"):
                entry["handled_at"] = now_text()
                marked.append(entry["id"])
        return marked

    return journal.change(path_of(run), mark)
