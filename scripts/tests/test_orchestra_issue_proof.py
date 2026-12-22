"""A task with several issues is verified only when each holds its proof; the refusal names issue and line."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"))

from orchestra import issue_proof  # noqa: E402
from orchestra.refusal import Refusal  # noqa: E402


def test_one_unproven_issue_refuses_and_is_named(monkeypatch):
    def check(task_id, reference):
        if reference.endswith("#2"):
            return Refusal("proof_missing", {"task_id": task_id, "issue": reference, "missing": ["page loads"]}), []
        return None, []

    monkeypatch.setattr(issue_proof, "check_issue", check)
    refusal, _ = issue_proof.check_issues("t1", ["o/r#1", "o/r#2"])
    assert refusal.details["issue"] == "o/r#2" and refusal.details["missing"] == ["o/r#2: page loads"]
    assert issue_proof.check_issues("t1", ["o/r#1", "o/r#3"]) == (None, [])
    assert issue_proof.references_of(["o/r#1", "o/r#1", "o/r#2"], Path(".")) == ["o/r#1", "o/r#2"]
