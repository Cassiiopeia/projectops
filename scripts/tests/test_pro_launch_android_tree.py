"""Android `app tree` / `app tap --desc` with a wm size/density override on, and a partial match that would press another element.

No device: the screen is a uiautomator dump rebuilt from the element list in the bug report (the real dump was not kept),
the backend is a fake that serves it and records taps.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

import pytest  # noqa: E402

from pro_launch.commands.app import gestures  # noqa: E402
from pro_launch.commands.app.actions import tap, tree  # noqa: E402

import app_input  # noqa: E402


def dump_xml(*nodes: tuple[str, str, bool]) -> str:
    """(content-desc, bounds, is clickable) rows > `uiautomator dump /dev/tty` output."""
    rows = "".join(f'<node text="" resource-id="" content-desc="{desc}" clickable="{str(is_clickable).lower()}" bounds="{bounds}"/>'
                   for desc, bounds, is_clickable in nodes)
    return f'<?xml version="1.0"?><hierarchy rotation="0">{rows}</hierarchy>\nUI hierchary dumped to: /dev/tty'


# Editor screen at 1536x2048: the analysis panel is one merged element whose center falls on the chip row
PANEL = ("분석 방식&#10;약 10분&#10;타구 1개", "[0,1648][1500,1848]", False)
CHIPS = [("가장 빠르게", "[27,1700][397,1844]", True), ("빠르게", "[398,1700][768,1844]", True),
         ("가장 정확하게", "[769,1700][1138,1844]", True)]
TAB_BAR = [("분석", "[0,1900][300,1990]", True), ("색상", "[600,1900][900,1990]", True)]

SCREEN_WITHOUT_TAB_BAR = app_input.ui_nodes(dump_xml(PANEL, *CHIPS))
SCREEN_WITH_TAB_BAR = app_input.ui_nodes(dump_xml(PANEL, *CHIPS, *TAB_BAR))

WM_OUTPUT_WITH_OVERRIDE = ("Physical size: 1080x2280\nOverride size: 1536x2048\n"
                           "Physical density: 480\nOverride density: 240\n")


class FakeAndroid:
    name = "android"
    selects_itself = False
    device_failure = None
    session_report: dict = {}

    def __init__(self, nodes, display_override=None):
        self.screen_nodes, self.override, self.tapped = nodes, display_override, []

    def nodes(self, dev):
        return self.screen_nodes

    def locale(self, dev):
        return "ko-KR"

    def display_override(self, dev):
        return self.override

    def tap_xy(self, dev, x, y):
        self.tapped.append((x, y))
        return True, ""


@pytest.fixture
def run_action(monkeypatch):
    """Runs tap/tree against a fake backend and returns the response dict instead of printing it."""
    def run(module, backend, **arguments):
        args = type("Args", (), {"device": None, "sel_text": None, "sel_id": None, "sel_desc": None, "at": None,
                                 "index": 0, "shot": None, **arguments})()
        responses = []
        monkeypatch.setattr(module, "backend_for", lambda _args: (backend, "R39M-fake", None))
        monkeypatch.setattr(module, "out", lambda payload: responses.append(payload) or 0)
        monkeypatch.setattr(gestures, "out", lambda payload: responses.append(payload) or 0)
        monkeypatch.setattr(tap, "before_shot", lambda *_: None)
        monkeypatch.setattr(tap, "gesture_result", lambda *call, **extra: responses.append({"ok": call[4], **extra}) or 0)
        action = module._app_tap if module is tap else module._app_tree
        action(args)
        return responses[-1]
    return run


# ── display override ─────────────────────────────────────────────

def test_wm_output_with_an_override_is_reported():
    assert app_input.parse_display_override(WM_OUTPUT_WITH_OVERRIDE) == {
        "physical_size": "1080x2280", "override_size": "1536x2048", "physical_density": "480", "override_density": "240"}


@pytest.mark.parametrize("output", ["Physical size: 1080x2280\nPhysical density: 480\n", "", None])
def test_wm_output_without_an_override_is_not_reported(output):
    assert app_input.parse_display_override(output) is None


def test_tree_names_the_display_override(run_action):
    override = app_input.parse_display_override(WM_OUTPUT_WITH_OVERRIDE)

    response = run_action(tree, FakeAndroid(SCREEN_WITHOUT_TAB_BAR, override))

    assert response["display_override"]["override_size"] == "1536x2048"
    assert "--at" in response["next"]


def test_tree_without_an_override_stays_as_before(run_action):
    response = run_action(tree, FakeAndroid(SCREEN_WITH_TAB_BAR))

    assert "display_override" not in response
    assert response["next"] == "app tap --text '<text from elements>'"


def test_not_found_names_the_display_override(run_action):
    override = app_input.parse_display_override(WM_OUTPUT_WITH_OVERRIDE)

    response = run_action(tap, FakeAndroid(SCREEN_WITHOUT_TAB_BAR, override), sel_desc="색상")

    assert response["code"] == "not_found"
    assert response["display_override"]["override_density"] == "240"
    assert "--at" in response["next"]


def test_not_found_without_an_override_has_no_override_fields(run_action):
    response = run_action(tap, FakeAndroid(SCREEN_WITHOUT_TAB_BAR), sel_desc="색상")

    assert response["code"] == "not_found"
    assert "display_override" not in response


# ── partial match that would press another element ───────────────

def test_partial_match_on_a_container_is_refused_when_a_chip_covers_its_center(run_action):
    backend = FakeAndroid(SCREEN_WITHOUT_TAB_BAR)

    response = run_action(tap, backend, sel_desc="분석")

    assert response["code"] == "partial_match_covered"
    assert response["covered_by"] == ["빠르게"]
    assert backend.tapped == []


def test_exact_match_on_the_tab_still_taps_its_center(run_action):
    backend = FakeAndroid(SCREEN_WITH_TAB_BAR)

    response = run_action(tap, backend, sel_desc="분석")

    assert response["ok"] is True
    assert backend.tapped == [(150, 1945)]


def test_partial_match_on_a_clickable_element_still_taps_it(run_action):
    row = ("설정 및 개인정보", "[0,100][1000,300]", True)
    inner_label = ("개인정보", "[400,150][700,250]", True)
    backend = FakeAndroid(app_input.ui_nodes(dump_xml(row, inner_label)))

    response = run_action(tap, backend, sel_desc="설정")

    assert response["ok"] is True
    assert backend.tapped == [(500, 200)]
