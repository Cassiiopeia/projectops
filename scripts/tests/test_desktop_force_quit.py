"""The Force Quit window does not lock the desktop, and only its close button can be pressed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from desktop_backends import macos_nodes  # noqa: E402
from pro_launch.commands.desktop import input_ops  # noqa: E402

FORCE_QUIT = {"owner": "loginwindow", "title": "Force Quit Applications", "subrole": "AXSystemDialog",
              "default_button": "Force Quit", "has_close_button": True, "is_complete": True,
              "roles": ["AXWindow", "AXScrollArea", "AXTable", "AXButton", "AXButton"]}


def test_only_the_exact_force_quit_structure_counts():
    assert macos_nodes.is_force_quit_window(FORCE_QUIT)
    assert macos_nodes.is_force_quit_window({**FORCE_QUIT, "title": "응용 프로그램 강제 종료", "default_button": "강제 종료"})
    for change in ({"owner": "SecurityAgent"}, {"title": "Login"}, {"subrole": "AXStandardWindow"},
                   {"default_button": "OK"}, {"has_close_button": False}, {"is_complete": False},
                   {"roles": FORCE_QUIT["roles"] + ["AXSecureTextField"]},
                   {"roles": FORCE_QUIT["roles"] + ["AXTextField"]}, {"roles": ["AXWindow"]}):
        assert not macos_nodes.is_force_quit_window({**FORCE_QUIT, **change}), change


def test_a_real_secure_window_beside_it_keeps_the_desktop_locked():
    assert macos_nodes.is_only_close_only_windows([21489], [21489])
    assert not macos_nodes.is_only_close_only_windows([21489, 900], [21489])
    assert not macos_nodes.is_only_close_only_windows([], [])
