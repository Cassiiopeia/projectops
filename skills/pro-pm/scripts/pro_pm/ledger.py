"""Status answers of several repos > the evidence ledger as a markdown table (repo, issue, state, evidence, what is missing)."""
from __future__ import annotations

ANOMALY_TEXT = {
    "multiple": "two status labels", "missing": "open with no status label",
    "still_open_done": "open but labeled done or cancelled", "not_finished": "closed but not labeled done or cancelled",
}


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "/")


def render_ledger(statuses: list[dict], evidence_by_repo: dict[str, list[dict]]) -> str:
    """Per-repo status answers + evidence rows > markdown (done issues first, then label problems, then repos without a scheme)"""
    lines = ["| repo | issue | state | evidence | missing |", "|---|---|---|---|---|"]
    for status in statuses:
        repo = status["repo"]
        for row in evidence_by_repo.get(repo, []):
            if row["is_missing"] is None:
                evidence, missing = "unknown", "comments not read"
            elif row["is_missing"]:
                evidence, missing = "no", "no image, run link, log excerpt or test table in the comments"
            else:
                evidence, missing = "yes (" + ", ".join(row["evidence"]) + ")", ""
            lines.append(f"| {repo} | #{row['number']} {_cell(row['title'])} | closed done | {evidence} | {missing} |")
        for item in status["label_anomalies"]:
            lines.append(f"| {repo} | #{item['number']} {_cell(item['title'])} | {item['state']} | - | {ANOMALY_TEXT[item['anomaly']]} |")
        if not status["has_status_scheme"]:
            lines.append(f"| {repo} | - | - | - | the repo has no status labels |")
    return "\n".join(lines) + "\n"
