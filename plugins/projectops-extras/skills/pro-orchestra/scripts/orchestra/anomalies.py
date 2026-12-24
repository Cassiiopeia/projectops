"""What the watcher found wrong, kept for this computer: one record per symptom, so a repeat is seen and gets an issue

A record holds what was seen (evidence is the watcher's own message), when and in which run, what was checked afterwards
and the issue. The second time a symptom without an issue comes back, the message says that one is required.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import store
from .leases import now_text

# First part of the watcher's event key > kept as a symptom; other keys are plain news
SYMPTOMS = ("limit", "unproven", "disk", "owner_ended", "owner_closed", "wake_held", "early_failed", "auto_next_failed",
            "lock_timeout")
FILE_NAME = "anomalies.json"
PRIVATE_FILE_MODE = 0o600
# Sightings kept per symptom: the count goes on, old evidence is dropped
SIGHTINGS_KEPT = 5


def file_path() -> Path:
    return store.work_dir(store.SKILL_FOLDER_NAME) / FILE_NAME


def seen(run: Path, event_key: str, text: str) -> str:
    """Record the event when it is a symptom > the message, with the order to open an issue once it has come back"""
    symptom = event_key.split(":", 1)[0]
    if symptom not in SYMPTOMS:
        return text
    with _records() as records:
        record = records.setdefault(symptom, {"count": 0, "issue": None, "checked": None, "sightings": []})
        record["count"] += 1
        # A re-check of an earlier sighting says nothing about this one
        record["checked"] = None
        record["sightings"] = [*record["sightings"], {"time": now_text(), "run": run.name, "seen": text}][-SIGHTINGS_KEPT:]
        count, issue = record["count"], record["issue"]
    if count < 2:
        return text
    order = f"see {issue}" if issue else f"open an issue and keep it: orchestra_cli.py anomaly note {symptom} --issue <url>"
    return f"{text} (seen {count} times on this computer: {order})"


class _records:
    """The records, read and written back under the file's lock"""

    def __enter__(self) -> dict:
        path = file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = store.locked(path)
        self._lock.__enter__()
        self._saved = store.read_json(path, {})
        return self._saved

    def __exit__(self, *error) -> None:
        if error[0] is None:
            store.write_json(file_path(), self._saved, PRIVATE_FILE_MODE)
        self._lock.__exit__(*error)


def cmd_anomaly_list(_args) -> dict:
    records = store.read_json(file_path(), {})
    open_names = [name for name, record in records.items() if record["count"] > 1 and not record["issue"]]
    lines = [f"{name}: {record['count']} time(s), issue {record['issue'] or '-'}, checked {record['checked'] or '-'}"
             for name, record in sorted(records.items())]
    return {"ok": True, "code": "ok", "anomalies": records, "needs_issue": open_names,
            "summary": "; ".join(lines) or "nothing recorded",
            "next": f"orchestra_cli.py anomaly note {open_names[0]} --issue <url>" if open_names else None}


def cmd_anomaly_note(args) -> dict:
    with _records() as records:
        record = records.get(args.symptom)
        if record is None:
            return {"ok": False, "code": "unknown_anomaly", "summary": f"nothing recorded as {args.symptom}",
                    "next": "orchestra_cli.py anomaly list"}
        record["checked"] = args.checked or record["checked"]
        record["issue"] = args.issue or record["issue"]
    return {"ok": True, "code": "ok", "symptom": args.symptom, "summary": f"{args.symptom} noted", "next": None}


def register(commands, common: argparse.ArgumentParser) -> None:
    anomaly = commands.add_parser("anomaly", help="what the watcher found wrong on this computer, and what was done")
    actions = anomaly.add_subparsers(dest="anomaly_action", required=True)
    listing = actions.add_parser("list", parents=[common], help="symptoms, counts, issues and re-checks")
    listing.set_defaults(handler=cmd_anomaly_list)
    note = actions.add_parser("note", parents=[common], help="keep the re-check result or the issue of a symptom")
    note.add_argument("symptom")
    note.add_argument("--checked", help="what was looked at afterwards and how it stood")
    note.add_argument("--issue", help="issue that follows this symptom")
    note.set_defaults(handler=cmd_anomaly_note)
