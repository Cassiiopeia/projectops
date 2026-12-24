"""The GitHub issue of a task: add --issue stores it, verify asks pro-github's issue-proof. The proof rule lives only there"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

from . import project
from .projectops_paths import projectops_home
from .refusal import Refusal

# Optional override for tests and trials (path to a projectops_cli.py)
GITHUB_CLI_PATH_ENV = "PRO_ORCHESTRA_GITHUB_CLI"
# Seconds one issue-proof call may take (issue, comments and version.yml over the network)
GITHUB_CLI_TIMEOUT_SECONDS = 60
# Accepted forms: issue URL, owner/repo and number, or a bare number of the origin repository
_URL_PATTERN = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)/?$")
_FULL_PATTERN = re.compile(r"^([\w.-]+)/([\w.-]+)#(\d+)$")
_NUMBER_PATTERN = re.compile(r"^#?(\d+)$")


def reference_of(value: str, root: Path) -> Union[str, Refusal]:
    """What the user typed > owner/repo#number"""
    text = value.strip()
    matched = _URL_PATTERN.match(text) or _FULL_PATTERN.match(text)
    if matched:
        return f"{matched.group(1)}/{matched.group(2)}#{matched.group(3)}"
    number = _NUMBER_PATTERN.match(text)
    origin = number and project.REMOTE_OWNER_REPO_PATTERN.search(project.origin_url(root) or "")
    if not origin:
        return Refusal("bad_issue", {"issue": text})
    return f"{origin.group(1)}/{origin.group(2)}#{number.group(1)}"


def references_of(values: Optional[list], root: Path) -> Union[list, Refusal]:
    """Every --issue > owner/repo#number list without repeats (empty when none was given)"""
    references: list = []
    for value in values or []:
        reference = reference_of(value, root)
        if isinstance(reference, Refusal):
            return reference
        references.append(reference)
    return list(dict.fromkeys(references))


def check_issues(task_id: str, references: list) -> tuple[Optional[Refusal], list[str]]:
    """Every issue must hold its proof: the refusal names each failing issue with its missing lines"""
    if len(references) == 1:
        return check_issue(task_id, references[0])
    failed: list = []
    missing: list = []
    warnings: list[str] = []
    for reference in references:
        refusal, found = check_issue(task_id, reference)
        warnings += found
        if refusal is None:
            continue
        if refusal.code != "proof_missing":
            return refusal, warnings
        failed.append(reference)
        missing += [f"{reference}: {line}" for line in refusal.details["missing"]]
    if not failed:
        return None, warnings
    return Refusal("proof_missing", {"task_id": task_id, "issue": ", ".join(failed), "missing": missing}), warnings


def check_issue(task_id: str, reference: str) -> tuple[Optional[Refusal], list[str]]:
    """(refusal, warnings): refusal is None when the issue holds its proof, and fails closed when the check cannot run.
    A UI issue with no picture, GIF or recording is a warning only (its text comes from the answer's visual block)
    """
    matched = _FULL_PATTERN.match(reference)
    cli = os.environ.get(GITHUB_CLI_PATH_ENV) or str(projectops_home() / "bin" / "projectops_cli.py")
    command = [sys.executable, cli, "github", "issue-proof", *matched.groups(), "--evidence-level", "block"]
    details = {"task_id": task_id, "issue": reference}
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=GITHUB_CLI_TIMEOUT_SECONDS, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        answer = json.loads(completed.stdout)
        if not isinstance(answer, dict) or "is_proven" not in answer:
            reason = answer.get("code") if isinstance(answer, dict) else "not_json_object"
            return Refusal("proof_unreadable", {**details, "reason": str(reason)}), []
        warnings = _visual_warnings(reference, answer.get("visual"))
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError) as error:
        return Refusal("proof_unreadable", {**details, "reason": type(error).__name__}), []
    if answer["is_proven"] is True:
        return None, warnings
    missing = answer.get("missing_proof") or _deferred_lines(answer) or ["no result evidence"]
    return Refusal("proof_missing", {**details, "missing": missing}), warnings


def _deferred_lines(answer: dict) -> list:
    """The "Done when" lines a result comment put off, with their reasons: they keep the task unverified"""
    rows = (answer.get("done_when") or {}).get("lines") or []
    return [f"line {row['line']} deferred (prove it, or move it with defer-line): {row['text']} - {row.get('deferred_reason')}"
            for row in rows if row.get("state") == "deferred"]


def _visual_warnings(reference: str, visual: object) -> list[str]:
    """issue-proof's visual block > one warning line when it says the result needs a picture, GIF or recording"""
    if not isinstance(visual, dict) or visual.get("is_missing") is not True:
        return []
    return [f"{reference} {visual.get('code', 'visual_evidence_recommended')}: looks like a UI change "
            f"({'; '.join(visual.get('reasons') or [])}) and no comment shows a picture, GIF or recording: {visual.get('hint', '')}"]
