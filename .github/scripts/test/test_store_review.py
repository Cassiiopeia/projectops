"""심사 정책과 배포 경합 회귀 검증. 외부 API 호출은 모두 대체한다."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("store_review", Path(__file__).parents[1] / "store_review.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
SALE = {"version": "1.0", "appVersionState": "READY_FOR_SALE"}
WAIT = {"version": "2.0", "appStoreState": "WAITING_FOR_REVIEW"}
ACTIVE = {**WAIT, "appVersionState": "IN_REVIEW"}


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


@pytest.mark.parametrize("event", ["workflow_dispatch", "push"])
def test_release_label_without_pat(monkeypatch, tmp_path, event):
    env = tmp_path / "env"
    for key, value in {"GITHUB_EVENT_NAME": event, "GITHUB_SHA": "a" * 40, "GITHUB_TOKEN": "test",
                       "GITHUB_ENV": str(env), "GITHUB_REF_NAME": "deploy", "INPUT_STORE_REVIEW": "default"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(review, "_github_call", lambda *args: [
        {"merged_at": "now", "base": {"ref": "main"}, "labels": [{"name": "store-review: replace"}]},
        {"merged_at": "now", "base": {"ref": "deploy"}, "labels": [{"name": "store-review: hold"}]}])
    assert review.main(["resolve", "--platform", "ios", "--version-file", str(tmp_path / "absent")]) == 0
    assert "STORE_REVIEW_POLICY=hold" in env.read_text()
    assert "STORE_REPLACE_IN_REVIEW=false" in env.read_text()


def test_old_fastfile_warning(monkeypatch, tmp_path):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("DEPLOY_MODE", "store_submit")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "outputs"))
    review.main(["report", "--result-file", str(tmp_path / "missing")])
    assert "Fastfile" in summary.read_text()


@pytest.mark.parametrize("changed", ["newer", "retag", "review", "removed", "unchanged"])
def test_queue_revalidation(monkeypatch, tmp_path, changed):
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
