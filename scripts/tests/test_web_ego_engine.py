"""Engine choice for `web signin` and the Ego Lite hand-over block (#1231)."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "pro-launch" / "scripts"))

from pro_launch.commands.web.actions import signin  # noqa: E402
from pro_launch.runtime import ego_engine, output  # noqa: E402

EGO_COMMAND = "/usr/local/bin/ego-browser"
PROBE_COMMAND = [EGO_COMMAND, "nodejs", "-e", "console.log('ego-browser ready')"]
ONBOARDING_MESSAGE = "Please complete the onboarding process first. A setup window has opened."


def _fake_probe(exit_code=0, stdout="ego-browser ready", stderr="", error=None):
    """Probe stand-in that records how it was called."""
    calls = []

    def run_probe(command, **options):
        calls.append((command, options))
        if error:
            raise error
        return subprocess.CompletedProcess(command, exit_code, stdout=stdout, stderr=stderr)

    run_probe.calls = calls
    return run_probe


@pytest.mark.parametrize(
    "requested, command, has_display, probe_options, is_signed_in, expected_engine, expected_reason, expected_probe_calls",
    [
        ("auto", EGO_COMMAND, True, {}, False, "ego", "ready", 1),
        ("auto", EGO_COMMAND, True, {"stdout": "", "stderr": "ego-browser ready\n"}, False, "ego", "ready", 1),
        ("auto", EGO_COMMAND, True, {}, True, "legacy", "signed_in_profile", 1),
        ("auto", None, True, {}, False, "legacy", "ego_not_found", 0),
        ("auto", EGO_COMMAND, True, {"exit_code": 1, "stdout": ONBOARDING_MESSAGE}, False, "legacy", "ego_not_onboarded", 1),
        ("auto", EGO_COMMAND, False, {}, False, "legacy", "ego_no_display", 0),
        ("auto", EGO_COMMAND, True, {"error": subprocess.TimeoutExpired("ego-browser", 20)}, False, "legacy", "ego_probe_timeout", 1),
        ("ego", None, True, {}, False, "unavailable", "ego_not_found", 0),
        ("legacy", EGO_COMMAND, True, {}, False, "legacy", "requested", 0),
    ],
)
def test_engine_decision_table(requested, command, has_display, probe_options, is_signed_in,
                               expected_engine, expected_reason, expected_probe_calls):
    run_probe = _fake_probe(**probe_options)
    # Same rule as signin: --engine legacy never runs the probe
    if requested == "legacy":
        availability = ego_engine.EgoAvailability(False, "not_checked", None)
    else:
        availability = ego_engine.check_ego_availability(
            find_command=lambda: command, check_display=lambda: has_display, run_probe=run_probe)
    decision = ego_engine.decide_engine(requested, availability, is_signed_in)

    assert (decision.engine, decision.reason) == (expected_engine, expected_reason)
    assert len(run_probe.calls) == expected_probe_calls
    if expected_probe_calls:
        probe_command, options = run_probe.calls[0]
        assert probe_command == PROBE_COMMAND
        assert options["timeout"] == ego_engine.EGO_PROBE_TIMEOUT_SECONDS == 20


def test_signin_handoff_fields():
    credential = {
        "name": "demo", "kind": "login", "provider": "google", "account": "demo@example.invalid",
        "password": "demo-password", "two_factor": "phone approval", "use_when": "demo only",
        "notes": "secret note",
    }
    policy = {"trust_device": "always"}

    handoff, error = ego_engine.build_signin_handoff(credential, policy)
    assert error is None
    assert set(handoff) == set(ego_engine.HANDOFF_FIELD_NAMES)
    assert handoff["second_factor"] == "phone approval"
    assert handoff["login_policy"] == policy
    assert "secret note" not in json.dumps(handoff)

    for missing in ("password", "account"):
        incomplete = {key: value for key, value in credential.items() if key != missing}
        handoff, error = ego_engine.build_signin_handoff(incomplete, policy)
        assert handoff is None
        # Own code and key: cred_field_missing means "fields = existing names" and carries a --cred-field fix signin does not take
        assert error["code"] == "signin_cred_incomplete"
        assert error["missing_fields"] == [missing] and "fields" not in error
        assert "--cred-field" not in error["next"] and "web signin --cred demo" in error["next"]

    without_provider = {key: value for key, value in credential.items() if key != "provider"}
    handoff, error = ego_engine.build_signin_handoff(without_provider, policy)
    assert error is None and handoff["provider"] is None

    with_username = {**{key: value for key, value in credential.items() if key != "account"}, "username": "login-name"}
    handoff, error = ego_engine.build_signin_handoff(with_username, policy)
    assert error is None and handoff["account"] == "login-name"


def _run_signin(monkeypatch, engine, availability, cred_name="demo"):
    """Run the real action with the credential store, profile marks and output stubbed; returns the emitted result."""
    emitted = []
    credential = {"name": "demo", "provider": "google", "account": "demo@example.invalid",
                  "password": "demo-password", "two_factor": "phone approval"}
    monkeypatch.setattr(signin, "load_cred", lambda name: (credential, None))
    monkeypatch.setattr(signin.ego_engine, "check_ego_availability", lambda: availability)
    monkeypatch.setattr(signin.credentials, "resolve_login_policy", lambda name: {"trust_device": "always"})
    monkeypatch.setattr(signin, "_has_signed_in_current_profile", lambda root, provider: False)
    monkeypatch.setattr(signin, "project_root", lambda args: None)
    monkeypatch.setattr(signin, "out", lambda payload: emitted.append(payload) or 0)
    signin.execute(argparse.Namespace(signin_cred=cred_name, engine=engine))
    return emitted[0]


def test_signin_results_use_ok_code_and_engine_field(monkeypatch):
    """A successful signin must carry code `ok` (the attempt tracker counts any other code as a failure); the engine is told by `engine`."""
    ready = ego_engine.EgoAvailability(True, "ready", "/usr/local/bin/ego-browser")
    missing = ego_engine.EgoAvailability(False, "ego_not_found", None)

    handed_over = _run_signin(monkeypatch, "auto", ready)
    assert (handed_over["ok"], handed_over["code"], handed_over["engine"]) == (True, "ok", "ego")
    assert set(handed_over["handoff"]) == set(ego_engine.HANDOFF_FIELD_NAMES)

    current = _run_signin(monkeypatch, "auto", missing)
    assert (current["ok"], current["code"], current["engine"]) == (True, "ok", "legacy")

    forced = _run_signin(monkeypatch, "ego", missing)
    assert (forced["ok"], forced["code"]) == (False, "ego_unavailable")


def test_signin_empty_cred_name_is_bad_args(monkeypatch):
    ready = ego_engine.EgoAvailability(True, "ready", EGO_COMMAND)
    for blank in ("", "   "):
        result = _run_signin(monkeypatch, "auto", ready, cred_name=blank)
        assert (result["ok"], result["code"]) == (False, "bad_args")
        assert "--cred" in result["error"]


@pytest.mark.parametrize("reason, advice_word", [
    ("ego_not_found", "install"),
    ("ego_not_onboarded", "open the ego lite app once"),
    ("ego_no_display", "no display"),
    ("ego_probe_timeout", "retry"),
])
def test_ego_unavailable_advice_per_reason(monkeypatch, reason, advice_word):
    result = _run_signin(monkeypatch, "ego", ego_engine.EgoAvailability(False, reason, None))
    assert (result["code"], result["reason"]) == ("ego_unavailable", reason)
    assert advice_word in result["next"].lower()
    assert "--engine legacy" in result["next"]


def test_brief_keeps_handoff_engine_and_reason_for_signin_only(monkeypatch):
    """--brief is the recommended flag; it must keep the hand-over and say which engine was picked and why."""
    monkeypatch.setitem(output.OUTPUT_CTX, "is_brief", True)
    monkeypatch.setitem(output.OUTPUT_CTX, "field_names", None)
    signin_result = output.shape_payload({"ok": True, "code": "ok", "action": "signin", "engine": "ego",
                                          "reason": "ready", "handoff": {"provider": "google"}, "extra": 1})
    assert {"engine", "reason", "handoff"} <= set(signin_result) and "extra" not in signin_result
    other_result = output.shape_payload({"ok": True, "code": "ok", "action": "click", "reason": "x", "engine": "y"})
    assert "reason" not in other_result and "engine" not in other_result
