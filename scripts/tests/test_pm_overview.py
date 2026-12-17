"""pro-pm: status rules, waiting list, evidence gaps, ledger and the commands over a fake GitHub (no network)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "pro-pm" / "scripts"))

from pro_pm import commands, memory_store  # noqa: E402
from pro_pm.ledger import render_ledger  # noqa: E402
from pro_pm.model import has_status_scheme, label_anomaly, open_decision  # noqa: E402
from pro_pm.report import build_digest, build_status, evidence_rows, waiting_for_person  # noqa: E402

EVIDENCE_COMMENT = "## Result\n\nCI: https://github.com/o/r/actions/runs/123456\n\n| test | result |\n|---|---|\n| unit | pass |\n"


def _issue(number, state="open", labels=(), reason=None, comments=0, created="2026-12-15T01:00:00Z", closed=None):
    return {"number": number, "title": f"issue {number}", "url": f"https://github.com/o/r/issues/{number}", "state": state,
            "state_reason": reason, "is_pull_request": False, "labels": list(labels), "assignees": [],
            "comments_count": comments, "created_at": created, "updated_at": created, "closed_at": closed}


def _snapshot(open_issues=(), changed=(), comments=None, unread=(), has_scheme=True):
    return {"repo": "o/r", "since_day": "2026-12-15", "has_status_scheme": has_scheme, "open_issues": list(open_issues),
            "issues_changed": list(changed), "merged_prs": [{"number": 9, "title": "pr", "url": "u", "merged_at": "2026-12-15T05:00:00Z"}],
            "comments": comments or {}, "unread_comment_numbers": list(unread)}


def test_label_anomaly_covers_the_four_problems_and_both_notations():
    assert label_anomaly(_issue(1, labels=["status: todo", "작업중"])) == "multiple"
    assert label_anomaly(_issue(2)) == "missing"
    assert label_anomaly(_issue(3, labels=["작업완료"])) == "still_open_done"
    assert label_anomaly(_issue(4, state="closed", labels=["status: in progress"])) == "not_finished"
    assert label_anomaly(_issue(5, labels=["작업중"])) is None
    assert label_anomaly(_issue(6, state="closed", labels=["취소"])) is None
    assert has_status_scheme(["bug", "작업전"]) and not has_status_scheme(["bug"])


def test_decision_line_opens_and_a_later_made_line_closes_it():
    assert open_decision(["hi", "Decision needed: ship now or wait?"]) == "ship now or wait?"
    assert open_decision(["결정 필요: 배포할까요?"]) == "배포할까요?"
    assert open_decision(["Decision needed: A or B", "Decision made: A"]) is None
    assert open_decision(["no decision here"]) is None


def test_waiting_list_has_status_and_decision_reasons():
    snapshot = _snapshot(
        open_issues=[_issue(1, labels=["status: feedback"]), _issue(2, labels=["status: in progress"], comments=1),
                     _issue(3, labels=["status: todo"]), _issue(4, labels=["status: in progress"], comments=1)],
        comments={2: ["Decision needed: which store first?"], 4: ["just a note"]})
    waiting = {w["number"]: w for w in waiting_for_person(snapshot)}
    assert set(waiting) == {1, 2}
    assert waiting[1]["status"] == "feedback" and waiting[2]["decision"] == "which store first?"
    assert [r["number"] for r in build_status(snapshot)["running"]] == [2, 4]


def test_evidence_rows_tell_yes_no_and_unknown():
    closed = "2026-12-15T09:00:00Z"
    snapshot = _snapshot(
        changed=[_issue(1, "closed", ["status: done"], "completed", 1, closed=closed),
                 _issue(2, "closed", ["status: done"], "completed", 1, closed=closed),
                 _issue(3, "closed", ["status: done"], "completed", 2, closed=closed),
                 _issue(4, "closed", [], "not_planned", 0, closed=closed),
                 _issue(5, "closed", ["status: done"], "completed", 0, closed="2026-12-14T09:00:00Z")],
        comments={1: [EVIDENCE_COMMENT], 2: ["done."]}, unread=[3])
    rows = {r["number"]: r for r in evidence_rows(snapshot)}
    assert set(rows) == {1, 2, 3}
    assert rows[1]["is_missing"] is False and rows[2]["is_missing"] is True and rows[3]["is_missing"] is None
    status = build_status(snapshot)
    assert [m["number"] for m in status["missing_evidence"]] == [2] and status["evidence_unknown"] == [3]
    digest = build_digest(snapshot)
    assert digest["closed_done_with_evidence"] == 1 and digest["merged_prs"][0]["number"] == 9


def test_ledger_lists_evidence_label_problems_and_missing_scheme():
    snapshot = _snapshot(open_issues=[_issue(7)], changed=[_issue(1, "closed", ["status: done"], "completed", 1, closed="2026-12-15T09:00:00Z")],
                         comments={1: ["done."]}, has_scheme=False)
    text = render_ledger([build_status(snapshot)], {"o/r": evidence_rows(snapshot)})
    assert "| o/r | #1 issue 1 | closed done | no |" in text
    assert "open with no status label" in text and "the repo has no status labels" in text


def _run_command(command, monkeypatch, capsys, snapshot, **overrides):
    monkeypatch.setattr(commands, "get_github_pat", lambda owner, repo: "token")
    monkeypatch.setattr(commands, "collect_repo", lambda owner, repo, pat, since, limit: snapshot)
    args = SimpleNamespace(repos="o/r", since="2026-12-15", comment_calls=5, ledger=False, **overrides)
    command(args)
    return json.loads(capsys.readouterr().out)


def test_gaps_command_records_a_recurring_gap_and_shows_it_only_after_two_days(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("PROJECTOPS_HOME", str(tmp_path))
    snapshot = _snapshot(changed=[_issue(1, "closed", ["status: done"], "completed", 1, closed="2026-12-15T09:00:00Z")], comments={1: ["done."]})
    monkeypatch.setattr(memory_store.memory, "today", lambda value=None: value or "2026-12-15")
    first = _run_command(commands.cmd_gaps, monkeypatch, capsys, snapshot)
    assert first["repos"][0]["missing_evidence"][0]["number"] == 1 and "memory" not in first and "learn_hint" not in first
    monkeypatch.setattr(memory_store.memory, "today", lambda value=None: value or "2026-12-16")
    second = _run_command(commands.cmd_gaps, monkeypatch, capsys, snapshot)
    assert "learn_hint" in second
    assert second["memory"][0]["rule"].startswith("closed done issues are left without result evidence")
    # Once per day per repo: the same day shows it no more
    assert "memory" not in _run_command(commands.cmd_status, monkeypatch, capsys, snapshot)


def test_bad_repos_argument_is_refused_with_usage(capsys):
    commands.cmd_status(SimpleNamespace(repos="nonsense", since=None, comment_calls=5))
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["code"] == "bad_args" and "usage" in answer
