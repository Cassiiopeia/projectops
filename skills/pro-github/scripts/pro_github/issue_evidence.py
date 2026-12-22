"""Issue evidence check shared by finish-issue and evidence-gaps: repo setting lookup > detection over issue comments"""
from __future__ import annotations

import urllib.error

from common.done_when import infer_kind, kind_hint, parse_done_when, review_done_when
from common.evidence import (
    LEVEL_BLOCK, LEVEL_OFF, NO_EVIDENCE_LINE_EXAMPLE, find_evidence, has_no_evidence_reason, read_evidence_settings,
)
from common.gh_client import GitHubAPIError
from common.visual_issue import visual_reasons

# Errors that leave the check undecided instead of failing the command
LOOKUP_ERRORS = (GitHubAPIError, urllib.error.URLError, TimeoutError, ConnectionError)

# Default-branch file holding metadata.template.options.evidence
VERSION_FILE_PATH = "version.yml"

# One line telling the agent how to satisfy the check
EVIDENCE_HINT = (f"attach a result capture (pro-github upload-image), a workflow run link, a log excerpt or a test result table "
                 f"in a comment, or write '{NO_EVIDENCE_LINE_EXAMPLE}' in the report when there is nothing to show")


def load_repo_evidence_settings(api, owner: str, repo: str, pat: str, level_override: str | None = None) -> dict:
    """version.yml on the default branch > evidence settings. An unreadable file falls back to defaults with a warning"""
    try:
        text = api.get_repo_file_text(owner, repo, VERSION_FILE_PATH, pat)
    except LOOKUP_ERRORS as error:
        settings = read_evidence_settings(None, level_override)
        settings["warnings"].append(f"could not read {VERSION_FILE_PATH} for the evidence setting, using defaults: {error}")
        return settings
    return read_evidence_settings(text, level_override)


def check_bodies(bodies: list[str], settings: dict) -> dict:
    """Bodies > {level, kinds_checked, evidence_found, is_missing}. Level off checks nothing"""
    if settings["level"] == LEVEL_OFF:
        return {"level": LEVEL_OFF, "kinds_checked": [], "evidence_found": [], "is_missing": False}
    found = find_evidence(bodies, settings["kinds"])
    return {"level": settings["level"], "kinds_checked": settings["kinds"], "evidence_found": found, "is_missing": not found}


# What to write when lines still lack proof
RESULT_COMMENT_HINT = ("write one comment with a \"Result\" heading that repeats the \"Done when\" lines, "
                       "each as [x] with its proof, or [ ] when not done, or [ ] ... — Deferred: <reason> when it cannot be "
                       "proven yet (or \"(proof: none, reason)\" on the line in the issue)")


def review_issue_lines(issue: dict, comments: list[dict], level: str) -> dict | None:
    """Issue (get_issue answer) > "Done when" review against the comments. None when the issue has no section (checked as before)

    A comment with "Evidence: none — reason" waives every named proof (not an unticked line) and is listed
    in no_evidence_reason. In an issue that looks like a UI change, a line that names no proof also wants a picture or video
    """
    lines = parse_done_when(issue.get("body"))
    if lines is None:
        return None
    reasons = [comment.get("url") for comment in comments if has_no_evidence_reason(comment.get("body") or "")]
    default_proofs = ("visual",) if visual_reasons(issue, comments) else ()
    review = review_done_when(lines, comments, is_strict=level == LEVEL_BLOCK, default_proofs=default_proofs,
                              is_proof_waived=bool(reasons))
    if not any(line.proofs for line in lines):
        hint = kind_hint(infer_kind(issue.get("title"), issue.get("labels") or []), comments)
        if hint:
            review["hints"].append(hint)
    if reasons:
        review["no_evidence_reason"] = reasons
    return review


def count_line_proofs(evidence: dict, done_when: dict | None) -> None:
    """A named proof found for a "Done when" line is evidence, also when the general kinds do not see it.
    Every line moved to a follow-up issue leaves nothing to prove here"""
    rows = done_when["lines"] if done_when else []
    if any(row["links"] for row in rows) or (rows and all(row["state"] == "moved" for row in rows)):
        evidence["is_missing"] = False


# What to write to mark a line that cannot be proven yet, or to move it
DEFERRED_HINT = ("prove the deferred lines, or move each to a follow-up issue with "
                 "defer-line {owner} {repo} {number} --line N --reason \"...\", then run finish-issue again")
