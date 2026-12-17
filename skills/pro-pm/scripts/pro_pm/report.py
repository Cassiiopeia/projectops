"""Snapshot > the answers of status, waiting, gaps and digest (pure functions; the same snapshot always gives the same answer)."""
from __future__ import annotations

from pro_pm.model import (CONTRIBUTOR_LABEL, WAITING_STATUS_KEYS, evidence_kinds, is_done_issue, label_anomaly,
                          open_decision, status_keys_of)

# Statuses worth listing as running work
RUNNING_STATUS_KEY = "in_progress"


def _brief(record: dict) -> dict:
    return {"number": record["number"], "title": record["title"][:100], "url": record["url"]}


def _all_issue_records(snapshot: dict) -> list[dict]:
    """Open issues plus issues changed in the window, each number once"""
    by_number = {r["number"]: r for r in snapshot["open_issues"]}
    for record in snapshot["issues_changed"]:
        by_number.setdefault(record["number"], record)
    return list(by_number.values())


def _closed_in_window(snapshot: dict) -> list[dict]:
    return [r for r in snapshot["issues_changed"] if r["state"] == "closed" and (r["closed_at"] or "") >= snapshot["since_day"]]


def waiting_for_person(snapshot: dict) -> list[dict]:
    """Open issues where a person must act: feedback or needs-review status, or an open decision line in the comments"""
    waiting = []
    for record in snapshot["open_issues"]:
        keys = status_keys_of(record["labels"])
        question = open_decision(snapshot["comments"].get(record["number"], []))
        status_key = next((k for k in keys if k in WAITING_STATUS_KEYS), None)
        if status_key or question:
            waiting.append({**_brief(record), "status": status_key, "decision": question})
    return waiting


def evidence_rows(snapshot: dict) -> list[dict]:
    """Issues closed as done in the window > evidence kinds found in the comments (unknown when the comments were not read)"""
    rows = []
    for record in _closed_in_window(snapshot):
        if not is_done_issue(record):
            continue
        number = record["number"]
        if record["comments_count"] and number not in snapshot["comments"]:
            rows.append({**_brief(record), "evidence": None, "is_missing": None})
            continue
        kinds = evidence_kinds(snapshot["comments"].get(number, []))
        rows.append({**_brief(record), "evidence": kinds, "is_missing": not kinds})
    return rows


def label_anomalies(snapshot: dict) -> list[dict]:
    """Status label problems; issues left to contributors are not listed"""
    found = []
    for record in _all_issue_records(snapshot):
        if CONTRIBUTOR_LABEL in record["labels"] and record["state"] == "open":
            continue
        kind = label_anomaly(record)
        if kind:
            found.append({**_brief(record), "state": record["state"], "anomaly": kind})
    return found


def build_status(snapshot: dict) -> dict:
    """One repo: running, waiting for a person, done in the window, missing evidence, label problems"""
    rows = evidence_rows(snapshot)
    running = [_brief(r) for r in snapshot["open_issues"] if RUNNING_STATUS_KEY in status_keys_of(r["labels"])]
    waiting = waiting_for_person(snapshot)
    listed_numbers = {item["number"] for item in running + waiting}
    return {
        "repo": snapshot["repo"], "has_status_scheme": snapshot["has_status_scheme"],
        "running": running,
        # Open and neither running nor waiting (todo, unlabelled): what "what is open" must also show
        "not_started": [_brief(r) for r in snapshot["open_issues"] if r["number"] not in listed_numbers],
        "waiting": waiting,
        "done": [{k: row[k] for k in ("number", "title", "url")} for row in rows],
        "missing_evidence": [{k: row[k] for k in ("number", "title", "url")} for row in rows if row["is_missing"]],
        "evidence_unknown": [row["number"] for row in rows if row["is_missing"] is None],
        "label_anomalies": label_anomalies(snapshot),
        "open_count": len(snapshot["open_issues"]),
        "unread_comment_numbers": snapshot["unread_comment_numbers"],
    }


def build_digest(snapshot: dict) -> dict:
    """One repo: the numbers of the window (opened, closed, merged PRs, evidence ratio)"""
    status = build_status(snapshot)
    opened = [r for r in snapshot["issues_changed"] if (r["created_at"] or "") >= snapshot["since_day"]]
    return {
        "repo": snapshot["repo"],
        "opened": [_brief(r) for r in opened],
        "closed_done": status["done"],
        "closed_done_with_evidence": len(status["done"]) - len(status["missing_evidence"]) - len(status["evidence_unknown"]),
        "missing_evidence": status["missing_evidence"],
        "merged_prs": [{"number": pr["number"], "title": pr["title"][:100], "url": pr["url"]} for pr in snapshot["merged_prs"]],
        "is_merged_pr_list_cut": snapshot.get("is_pr_list_full", False),
        "running": status["running"], "waiting": status["waiting"],
    }
