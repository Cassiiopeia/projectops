"""심사 정책과 배포 경합 회귀 검증. 외부 API 호출은 모두 대체한다."""
import importlib.util
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("store_review", Path(__file__).parents[1] / "store_review.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
SALE = {"version": "1.0", "appVersionState": "READY_FOR_SALE"}
WAIT = {"version": "2.0", "appStoreState": "WAITING_FOR_REVIEW"}
ACTIVE = {**WAIT, "appVersionState": "IN_REVIEW"}


@pytest.fixture(autouse=True)
def passed_queue(monkeypatch):
    monkeypatch.setattr(review.time, "sleep", lambda _: None)
    monkeypatch.setattr(review, "read_queue_entry", lambda e: {"commit_sha": e["object_sha"], "payload": {"waiting_for": "1.0"}})
    monkeypatch.setattr(review, "has_open_submission", lambda _: False)
    monkeypatch.setattr(review, "open_held_issue_once", lambda _: None)


@pytest.mark.parametrize("policy,versions,version,submits,expected", [
    ("auto", [SALE, WAIT], "2.1", True, "replace"),
    ("auto", [SALE, ACTIVE], "2.1", True, "queue"),
    ("auto", [WAIT], "2.1", True, "queue"),
    ("replace", [ACTIVE], "1.9", True, "skip"),
    ("replace", [ACTIVE], "2.0.0", True, "skip"),
    ("replace", [WAIT], None, True, "skip"),
    ("auto", [SALE], "3", False, "prepare"),
    ("auto", [WAIT], "3", False, "hold"),
    ("hold", [], "3", True, "hold"),
    ("hold", [SALE], "3", False, "hold"),
    ("auto", None, "3", True, "queue"),
])
def test_decision(policy, versions, version, submits, expected):
    assert review.decide(policy, versions, version, submits)["action"] == expected


@pytest.mark.parametrize("changed", ["newer", "retag", "review", "removed", "unchanged"])
def test_queue_revalidation(monkeypatch, tmp_path, changed):
    monkeypatch.setattr(review, "is_deploy_ancestor", lambda sha: True)
    refs = [{"ref": "refs/tags/store-queue/ios/3.0/7", "object": {"sha": "a" * 40, "type": "commit"}}]
    if changed == "newer":
        refs.append({"ref": "refs/tags/store-queue/ios/3.0/8", "object": refs[0]["object"]})
    if changed == "retag":
        refs[0]["object"]["sha"] = "b" * 40
    if changed == "removed":
        refs.clear()
    monkeypatch.setattr(review, "list_queue_entries", lambda platform: review.queue_entries_from_refs(refs, platform))
    monkeypatch.setattr(review, "read_app_store_versions", lambda _: [ACTIVE] if changed == "review" else [SALE])
    output = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    review.main(["queue-check", "--platform", "ios", "--bundle-id", "example",
                 "--expected-ref", "refs/tags/store-queue/ios/3.0/7", "--expected-object", "a" * 40])
    assert ("ready=true" in output.read_text()) == (changed == "unchanged")


def test_hold_freezes_queue(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("version.yml").write_text("store:\n  review_policy: hold\n")
    monkeypatch.setenv("GITHUB_OUTPUT", "out")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", "summary")
    monkeypatch.setattr(review, "list_queue_entries", lambda _: pytest.fail("hold must leave tags alone"))
    review.main(["queue-due", "--platform", "ios", "--bundle-id", "app", "--payload-out", "payload"])
    assert "due=false" in Path("out").read_text()
    assert "hold" in Path("summary").read_text()


@pytest.mark.parametrize("trusted", [True, False])
def test_skip_untrusted_tags_without_deletion(monkeypatch, tmp_path, capsys, trusted):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", "out")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", "summary")
    refs = [{"ref": f"refs/tags/store-queue/ios/{i}.0/1", "object": {"sha": str(i)*40, "type": "commit"}}
            for i in (1, 2, 3)]
    monkeypatch.setattr(review, "list_queue_entries", lambda p: review.queue_entries_from_refs(refs, p))
    monkeypatch.setattr(review, "read_app_store_versions", lambda _: [SALE])
    monkeypatch.setattr(review, "is_deploy_ancestor", lambda sha: trusted and sha == "2"*40)
    deleted = []
    monkeypatch.setattr(review, "delete_queue_entries", lambda entries: deleted.extend(entries) or entries)
    review.main(["queue-due", "--platform", "ios", "--bundle-id", "app", "--payload-out", "payload"])
    assert "::error::" in capsys.readouterr().out
    assert not deleted
    if trusted:
        assert "version=2.0" in Path("out").read_text()
        review.main(["queue-check", "--platform", "ios", "--bundle-id", "app", "--expected-ref", refs[1]["ref"], "--expected-object", "2"*40])
        assert "ready=true" in Path("out").read_text()
        review.main(["queue-clear", "--platform", "ios", "--version", "2.0", "--build", "1"])
        assert [e["version"] for e in deleted] == ["2.0"]
    else:
        assert "due=false" in Path("out").read_text()


def test_platform_policy_overrides_the_shared_one():
    text = "store:\n  review_policy: auto\n  android:\n    review_policy: hold\n"
    assert review.read_review_policy(text, "ios") == "auto"
    assert review.read_review_policy_entry(text, "android") == ("hold", "store.android.review_policy")
    other_block = "store:\n  macos:\n    review_policy: hold\n"
    assert review.read_review_policy(other_block, "ios") is None and review.read_review_policy(other_block) is None
    nested_only = "store:\n  android:\n    review_policy: hold\n"
    assert review.read_review_policy(nested_only, "ios") is None and review.read_review_policy(nested_only) is None


@pytest.mark.parametrize("before", ["version: 1\n", "store:\n  review_policy: auto\n", "store:\n  ios:\n"])
def test_set_platform_policy_keeps_the_other(before):
    after = review.set_review_policy(before, "hold", "ios")
    after = review.set_review_policy(after, "queue", "android")
    after = review.set_review_policy(after, "replace")
    assert [review.read_review_policy(after, platform) for platform in ("ios", "android", None)] == ["hold", "queue", "replace"]


@pytest.mark.parametrize("states,uploads", [
    ([], True), (["IN_REVIEW"], False), (["QUEUED"], False), (["PUBLISHED", "IN_REVIEW"], True), (["DRAFT"], True),
])
def test_first_release_gate_stops_only_a_running_first_review(states, uploads):
    sys.path.insert(0, str(Path(__file__).parents[1]))
    import play_review_gate as gate
    releases = [{"releaseLifecycleState": f"RELEASE_LIFECYCLE_STATE_{state}"} for state in states]
    assert gate.judge("first-release", releases, "")[0] is uploads
    assert gate.judge("first-release", None, "unread")[0] and not gate.judge("strict", None, "unread")[0]


@pytest.mark.parametrize("state,canceled_at,resubmitted,deploy_mode,submits", [
    ("REJECTED", None, False, "", False),
    ("METADATA_REJECTED", None, False, "", False),
    ("DEVELOPER_REJECTED", None, False, "", False),
    ("PREPARE_FOR_SUBMISSION", None, False, "", False),
    ("DEVELOPER_REJECTED", 100, False, "", True),
    ("DEVELOPER_REJECTED", 100, True, "", False),
    ("READY_FOR_SALE", None, False, "", True),
    ("READY_FOR_SALE", None, False, "store_submit", True),
    ("READY_FOR_SALE", None, False, "store_only", False),
])
def test_queued_submit_needs_proof(monkeypatch, tmp_path, state, canceled_at, resubmitted, deploy_mode, submits):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", "out")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", "summary")
    monkeypatch.setenv("STORE_QUEUE_DEPLOY_MODE", deploy_mode)
    monkeypatch.delenv("STORE_DEPLOY_SHA", raising=False)
    refs = [{"ref": "refs/tags/store-queue/ios/3.0/7", "object": {"sha": "a" * 40, "type": "commit"}}]
    payload = {"waiting_for": "2.0", "canceled_at": canceled_at}
    monkeypatch.setattr(review, "read_queue_entry", lambda e: {"commit_sha": "a" * 40, "payload": payload})
    monkeypatch.setattr(review, "is_deploy_ancestor", lambda sha: True)
    monkeypatch.setattr(review, "list_queue_entries", lambda p: review.queue_entries_from_refs(refs, p))
    monkeypatch.setattr(review, "read_app_store_versions", lambda _: [SALE, {"version": "2.0", "appVersionState": state}])
    monkeypatch.setattr(review, "read_submissions_since", lambda *_: resubmitted)
    monkeypatch.setattr(review, "delete_queue_entries", lambda entries: pytest.fail("the tag must stay") if entries else [])
    review.main(["queue-due", "--platform", "ios", "--bundle-id", "app", "--payload-out", "payload"])
    review.main(["queue-check", "--platform", "ios", "--bundle-id", "app", "--expected-ref", refs[0]["ref"], "--expected-object", "a" * 40])
    output = Path("out").read_text()
    assert ("due=true" in output) == submits
    assert ("ready=true" in output) == submits


# 실제 조회 모양: 소수 2·3자리 혼재, 제출 전 항목은 null
@pytest.mark.parametrize("dates,expected", [
    (["2026-12-24T11:46:30.128Z", "2026-12-23T01:00:00.99Z"], False),
    (["2026-12-26T18:23:33.99Z", "2026-12-24T11:46:30.128Z"], True),
    (["2026-12-24T11:46:30.128Z", None], None),
    (["2026-12-24T11:46:30.128Z", "yesterday"], None),
    ([], None),
])
def test_submissions_since_needs_every_date(monkeypatch, dates, expected):
    import sys, types
    client = types.SimpleNamespace(AscError=type("AscError", (Exception,), {}), token_from_env=lambda: "t",
                                   find_app_id=lambda *_: "1",
                                   get_all=lambda *_: [{"attributes": {"submittedDate": date}} for date in dates])
    monkeypatch.setitem(sys.modules, "asc_client", client)
    since = review.parse_submitted_date("2026-12-25T00:00:00Z")
    assert review.read_submissions_since("app", since) is expected


def test_held_issue_is_opened_once(monkeypatch):
    monkeypatch.undo()
    issues = []

    def call(method, path, payload=None):
        if method == "POST":
            issues.append(payload)
        return list(issues)

    monkeypatch.setattr(review, "_github_call", call)
    entry = {"platform": "ios", "version": "3.0", "build": 7}
    review.open_held_issue_once(entry)
    review.open_held_issue_once(entry)
    assert len(issues) == 1
    assert not any(word in (issues[0]["title"] + issues[0]["body"]).lower() for word in ("reject", "거절", "철회", "submission"))


@pytest.mark.parametrize("configured,owner_type,refused,expected", [
    ("helper", "Organization", False, ["helper"]),
    (None, "User", False, ["owner"]),
    (None, "Organization", False, None),
    ("helper", "Organization", True, None),
])
def test_held_issue_assignee(monkeypatch, tmp_path, configured, owner_type, refused, expected):
    monkeypatch.undo()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STORE_DEPLOY_SHA", raising=False)
    Path("version.yml").write_text(f"store:\n  queue_notify: {configured}\n" if configured else "version: 1\n")
    created = []

    def call(method, path, payload=None):
        if method == "POST":
            if refused and "assignees" in payload:
                raise review.urllib.error.HTTPError("", 422, "", {}, None)
            created.append(payload)
            return {}
        return {"owner": {"login": "owner", "type": owner_type}} if path == "" else []

    monkeypatch.setattr(review, "_github_call", call)
    review.open_held_issue_once({"platform": "ios", "version": "3.0", "build": 7})
    assert [issue.get("assignees") for issue in created] == [expected]


@pytest.mark.parametrize("answers,notices", [([None, None, [SALE]], 0), ([None, None, None], 1)])
def test_version_lookup_notifies_after_three_failures(monkeypatch, answers, notices):
    left, told = list(answers), []
    monkeypatch.setattr(review, "read_app_store_versions", lambda _: left.pop(0))
    monkeypatch.setattr(review, "open_held_issue_once", told.append)
    review._queue_versions([{"platform": "ios", "version": "3.0", "build": 7}], "app")
    assert len(told) == notices and not left
