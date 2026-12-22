"""Profile marks carry an account, and open --need kind:name@account only picks a profile with that account.

No browser: profile_with_marks reads the device ledger, which the tests stand in for.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from pro_launch.runtime import browser_profiles, device_ledger, device_marks  # noqa: E402


def _ledger_with(accounts):
    return {"devices": {
        "browser-profile:youtube": {"marks": [{"kind": "login", "name": "google", "account": accounts[0]}]},
        "browser-profile:work": {"marks": [{"kind": "login", "name": "google", "account": accounts[1]}]},
    }}


@pytest.fixture
def ledger(monkeypatch):
    def _set(accounts):
        monkeypatch.setattr(device_ledger, "read_ledger", lambda: _ledger_with(accounts))
        monkeypatch.setattr(browser_profiles, "shared_profile_names", lambda: ["work", "youtube"])
    return _set


def test_need_with_account_picks_only_that_account(ledger, tmp_path):
    ledger(("alice@example.com", "bob@example.com"))
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@bob@example.com"]) == "work"
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@alice@example.com"]) == "youtube"


def test_need_with_unknown_account_matches_nothing(ledger, tmp_path):
    ledger(("alice@example.com", "bob@example.com"))
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@carol@example.com"]) is None


def test_plain_need_still_matches_any_account(ledger, tmp_path):
    ledger(("alice@example.com", "bob@example.com"))
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google"]) in ("work", "youtube")


def test_account_match_is_case_insensitive(ledger, tmp_path):
    ledger(("Alice@Example.com", "bob@example.com"))
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@alice@example.com"]) == "youtube"


def test_mark_without_account_does_not_match_account_need(ledger, tmp_path):
    ledger((None, "bob@example.com"))
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@alice@example.com"]) is None
    assert browser_profiles.profile_with_marks(tmp_path, ["login:google@bob@example.com"]) == "work"
