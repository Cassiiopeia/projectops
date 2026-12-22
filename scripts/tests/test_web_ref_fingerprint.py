"""A ref re-stamped by a later find/inspect must not silently act on a different element.

Pure-function checks on the fingerprint helpers in element.py — no browser.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from pro_launch.commands.web.element import record_ref_fingerprints, ref_fingerprint_mismatch  # noqa: E402
from pro_launch.runtime import creds  # noqa: E402


def test_same_element_passes():
    state = {}
    record_ref_fingerprints(state, [{"ref": 1, "tag": "button", "text": "Next"}])
    assert ref_fingerprint_mismatch(state, SimpleNamespace(ref=1), {"tag": "button", "text": "Next"}) is None


def test_restamped_ref_to_input_is_caught():
    state = {}
    record_ref_fingerprints(state, [{"ref": 1, "tag": "button", "text": "Next"}])
    failure = ref_fingerprint_mismatch(state, SimpleNamespace(ref=1), {"tag": "input", "text": ""})
    assert failure and failure["code"] == "ref_stale"


def test_text_change_is_caught():
    state = {}
    record_ref_fingerprints(state, [{"ref": 1, "tag": "button", "text": "Next"}])
    failure = ref_fingerprint_mismatch(state, SimpleNamespace(ref=1), {"tag": "button", "text": "Cancel"})
    assert failure and failure["code"] == "ref_stale"


def test_icon_words_and_typed_values_are_not_a_change():
    state = {}
    record_ref_fingerprints(state, [{"ref": 1, "tag": "button", "text": "Delete"},
                                    {"ref": 2, "tag": "button", "text": "icon:close"},
                                    {"ref": 3, "tag": "input", "text": "old value"}])
    for ref, tag, text in ((1, "button", "delete Delete"), (2, "button", "close"), (3, "input", "new")):
        info = {"tag": tag, "text": text, "icons": ["delete", "close"]}
        assert ref_fingerprint_mismatch(state, SimpleNamespace(ref=ref), info) is None
    longer = {"tag": "button", "text": "Delete account", "icons": []}
    assert ref_fingerprint_mismatch(state, SimpleNamespace(ref=1), longer)["code"] == "ref_stale"


def test_no_fingerprint_recorded_passes():
    assert ref_fingerprint_mismatch({}, SimpleNamespace(ref=1), {"tag": "input", "text": ""}) is None


def test_selector_actions_are_not_guarded():
    state = {}
    record_ref_fingerprints(state, [{"ref": 1, "tag": "button", "text": "Next"}])
    assert ref_fingerprint_mismatch(state, SimpleNamespace(ref=None), {"tag": "input", "text": ""}) is None


def test_cred_field_missing_account_suggests_text(monkeypatch):
    monkeypatch.setattr(creds, "load_cred", lambda name: ({"password": "x"}, None))
    value, err = creds.cred_field("some-cred", "account")
    assert value is None and err["code"] == "cred_field_missing"
    assert "--text" in err["next"]
