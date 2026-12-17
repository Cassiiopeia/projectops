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


def refusal_of(task_id: str, reference: str) -> Optional[Refusal]:
    """None when the issue holds its proof; fails closed when the check cannot run"""
    matched = _FULL_PATTERN.match(reference)
    cli = os.environ.get(GITHUB_CLI_PATH_ENV) or str(projectops_home() / "bin" / "projectops_cli.py")
    command = [sys.executable, cli, "github", "issue-proof", *matched.groups(), "--evidence-level", "block"]
    details = {"task_id": task_id, "issue": reference}
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=GITHUB_CLI_TIMEOUT_SECONDS, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        answer = json.loads(completed.stdout)
        if answer.get("is_proven") is True:
            return None
        if "is_proven" not in answer:
            return Refusal("proof_unreadable", {**details, "reason": str(answer.get("code"))})
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError) as error:
        return Refusal("proof_unreadable", {**details, "reason": type(error).__name__})
    return Refusal("proof_missing", {**details, "missing": answer.get("missing_proof") or ["no result evidence"]})
