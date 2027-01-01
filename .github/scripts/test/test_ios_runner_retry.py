"""iOS runner retry: Xcode 27 first, the old SDK only on the last attempt and never after the cutoff (stdlib + pytest)."""
import datetime
import glob
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
import ios_runner_help as helper  # noqa: E402
import select_xcode  # noqa: E402

BEFORE_CUTOFF = datetime.date(2027, 3, 14)
AFTER_CUTOFF = datetime.date(2027, 3, 15)
RUN = {"id": 1, "path": ".github/workflows/x.yaml", "html_url": "u", "event": "push"}


@pytest.fixture(autouse=True)
def quiet_lookups(monkeypatch):
    monkeypatch.delenv("IOS_RUNNER_MAX_ATTEMPTS", raising=False)
    monkeypatch.setenv("IOS_FALLBACK_RUNNER", "macos-26")
    monkeypatch.setenv("IOS_FALLBACK_XCODE", "26.6")
    monkeypatch.setattr(helper, "newer_run", lambda repository, run: None)
    monkeypatch.setattr(helper, "submitted_version", lambda repository, run: None)


def pretend_today(monkeypatch, today):
    monkeypatch.setattr(helper, "too_old_xcode", lambda xcode: select_xcode.too_old_xcode(xcode, today))


def test_no_runner_retries_five_times_then_falls_back(monkeypatch):
    """Attempts 1 to 5 lead to another one, the 6th is the fallback, then it stops"""
    pretend_today(monkeypatch, BEFORE_CUTOFF)
    reasons = [helper.stop_reason("o/r", RUN, attempt) for attempt in range(1, 7)]
    assert reasons[:5] == [None] * 5
    assert reasons[5]


def test_fallback_is_refused_from_the_cutoff(monkeypatch):
    """Before the date the 6th attempt starts, from the date it does not"""
    pretend_today(monkeypatch, AFTER_CUTOFF)
    assert helper.stop_reason("o/r", RUN, 4) is None
    assert "26.6" in helper.stop_reason("o/r", RUN, 5)
    assert select_xcode.too_old_xcode("26.6", BEFORE_CUTOFF) is None
    assert select_xcode.too_old_xcode("26.6", AFTER_CUTOFF)
    assert select_xcode.too_old_xcode("27.0", AFTER_CUTOFF) is None


def test_other_failures_are_not_rerun(monkeypatch):
    """A compile or signing failure next to a missing runner stops the automatic rerun"""
    posted = []
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("RUN_ID", "1")
    monkeypatch.setenv("RUN_ATTEMPT", "1")
    monkeypatch.setattr(helper, "failed_jobs", lambda *args: (["Set up"], ["iOS build"]))
    monkeypatch.setattr(helper, "post", lambda *args, **kwargs: posted.append(args))
    assert helper.rerun_without_runner() == 0
    assert posted == []


def test_old_sdk_build_is_named_in_the_summary():
    assert "ITMS-90725" in "\n".join(select_xcode.upload_summary("26.6", "26.5"))
    assert "ITMS-90725" not in "\n".join(select_xcode.upload_summary("27.0", "27.0"))


def workflow_conditions() -> list[str]:
    """Every fallback condition written in the iOS upload workflows"""
    paths = glob.glob(str(ROOT / ".github/workflows/project-types/**/*IOS*TESTFLIGHT.yaml"), recursive=True)
    assert len(paths) == 3
    found = []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        assert '["2","4","6","8"]' not in text
        found += re.findall(r"github\.run_attempt > 1 && .*?\)\)(?= && vars\.IOS_FALLBACK)", text)
    assert found
    return found


def is_fallback_in_workflow(condition: str, attempt: int, variable: str) -> bool:
    """The Actions expression, evaluated in Python (numbers only)"""
    code = condition.replace("fromJSON(vars.IOS_RUNNER_MAX_ATTEMPTS || '6')", str(int(variable or helper.DEFAULT_MAX_ATTEMPTS)))
    code = code.replace("github.run_attempt", str(attempt)).replace("&&", "and").replace("||", "or")
    return bool(eval(code, {"__builtins__": {}}))


@pytest.mark.parametrize("variable", ["", "1", "2", "6", "8", "20"])
def test_workflows_and_script_agree_on_the_fallback_attempt(monkeypatch, variable):
    """Same last attempt on both sides: never the first, never past the cap, none when retries are off"""
    if variable:
        monkeypatch.setenv("IOS_RUNNER_MAX_ATTEMPTS", variable)
    last = helper.max_attempts()
    for condition in set(workflow_conditions()):
        for attempt in range(1, 10):
            expected = last > 1 and attempt >= last
            assert is_fallback_in_workflow(condition, attempt, variable) is expected, (attempt, variable)
