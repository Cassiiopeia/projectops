"""Pure rules over issue records: status, waiting for a person, evidence gaps (same input, same answer; no network)."""
from __future__ import annotations

import re

from common.evidence import find_evidence
from common.github_rest.labels import LABEL_ALIAS_GROUPS

# status key > the English standard label; the Korean notation comes from the shared alias table (single source)
STATUS_ENGLISH_LABELS = {
    "todo": "status: todo", "in_progress": "status: in progress", "needs_review": "status: needs review",
    "feedback": "status: feedback", "done": "status: done", "on_hold": "status: on hold", "cancelled": "status: cancelled",
}
STATUS_GROUPS = {key: next(group for group in LABEL_ALIAS_GROUPS if english in group)[::-1]
                 for key, english in STATUS_ENGLISH_LABELS.items()}
STATUS_KEY_BY_LABEL = {label: key for key, names in STATUS_GROUPS.items() for label in names}
# Statuses where a person must act next: review the result, or answer the feedback
WAITING_STATUS_KEYS = ("needs_review", "feedback")
# One comment line that names the decision the person must make; a later "made" line closes it
DECISION_NEEDED_PATTERN = re.compile(r"^\s*(?:decision needed|결정 필요)\s*:\s*(\S.*)$", re.IGNORECASE | re.MULTILINE)
DECISION_MADE_PATTERN = re.compile(r"^\s*(?:decision made|결정함)\s*:", re.IGNORECASE | re.MULTILINE)
# Labels that make an issue contributors' work: left alone by every plan
CONTRIBUTOR_LABEL = "good first issue"
DECISION_TEXT_LIMIT = 200


def status_keys_of(labels: list[str]) -> list[str]:
    """Labels > status keys on the issue (alias notations of one status count once)"""
    keys: list[str] = []
    for label in labels:
        key = STATUS_KEY_BY_LABEL.get(label)
        if key and key not in keys:
            keys.append(key)
    return keys


def has_status_scheme(repo_labels: list[str]) -> bool:
    """Whether the repo has any status label at all"""
    return any(label in STATUS_KEY_BY_LABEL for label in repo_labels)


def label_anomaly(record: dict) -> str | None:
    """Issue record > status label problem (multiple, missing, still_open_done, not_finished) or None"""
    keys = status_keys_of(record["labels"])
    if len(keys) > 1:
        return "multiple"
    is_open = record["state"] == "open"
    if is_open and not keys:
        return "missing"
    if is_open and keys[0] in ("done", "cancelled"):
        return "still_open_done"
    if not is_open and (not keys or keys[0] not in ("done", "cancelled")):
        return "not_finished"
    return None


def is_done_issue(record: dict) -> bool:
    """Closed as done: a done label, or closed as completed with no state label. Cancelled and not planned never count"""
    keys = status_keys_of(record["labels"])
    if "cancelled" in keys or record.get("state_reason") == "not_planned":
        return False
    return "done" in keys or (record.get("state_reason") == "completed" and not keys)


def open_decision(comment_bodies: list[str]) -> str | None:
    """Comment bodies (oldest first) > the open decision question, or None when none was asked or the last one is closed"""
    question = None
    for body in comment_bodies:
        for match in DECISION_NEEDED_PATTERN.finditer(body or ""):
            question = match.group(1).strip()[:DECISION_TEXT_LIMIT]
        if question and DECISION_MADE_PATTERN.search(body or "") and not DECISION_NEEDED_PATTERN.search(body or ""):
            question = None
    return question


def evidence_kinds(comment_bodies: list[str]) -> list[str]:
    """Comment bodies > evidence kinds found (the issue body describes the problem and does not count)"""
    return find_evidence(comment_bodies)


def canonical_status_label(key: str, repo_labels: list[str]) -> str:
    """Status key > the notation the repo has (English standard when it has both or neither)"""
    english, korean = STATUS_GROUPS[key]
    return korean if korean in repo_labels and english not in repo_labels else english

