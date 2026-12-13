"""`click` and `press` replies say what changed on screen, so the next step needs no extra read.

No browser: the page is a stand-in that returns the visible text it was given.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from pro_launch.commands.web import screen_changes  # noqa: E402
from pro_launch.runtime import output  # noqa: E402


def test_lines_that_appeared_and_disappeared_are_listed_in_screen_order():
    before = "Awards\nSave\nGrand Prize\n"
    after = "Awards\n  Saving…  \nGrand Prize\nAward saved\n"

    changes = screen_changes.describe_changes(before, after)

    assert changes == {"appeared": ["Saving…", "Award saved"], "disappeared": ["Save"]}


def test_a_second_copy_of_a_line_counts_as_new():
    assert screen_changes.describe_changes("Edit", "Edit\nEdit") == {"appeared": ["Edit"]}


def test_an_unchanged_or_unreadable_screen_adds_nothing():
    assert screen_changes.describe_changes("same\ntext", "same\ntext") is None
    assert screen_changes.describe_changes(None, "text") is None


def test_a_large_change_stays_small_and_says_how_much_was_left_out():
    after = "\n".join(f"row {number} " + "x" * 200 for number in range(40))

    changes = screen_changes.describe_changes("", after)

    assert len(changes["appeared"]) == screen_changes.MAXIMUM_LINES
    assert max(len(line) for line in changes["appeared"]) <= screen_changes.MAXIMUM_LINE_CHARACTERS
    assert changes["more_appeared"] == 40 - screen_changes.MAXIMUM_LINES


def test_the_visible_text_of_a_page_that_cannot_be_read_is_none():
    def fail(_script):
        raise RuntimeError("Execution context was destroyed")

    assert screen_changes.read_visible_text(SimpleNamespace(evaluate=fail)) is None


def test_brief_output_keeps_the_changes_for_click_and_press(monkeypatch):
    monkeypatch.setitem(output.OUTPUT_CTX, "is_brief", True)
    for action in ("click", "press"):
        shaped = output.shape_payload({"ok": True, "action": action, "screen_changes": {"appeared": ["Saved"]}})

        assert shaped["screen_changes"] == {"appeared": ["Saved"]}
