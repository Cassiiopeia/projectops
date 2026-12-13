"""`web click` must not stall when the clicked element stops matching its selector (#1419).

A Playwright locator re-runs its selector on every call. A button whose label changes on click ("Save" > "Saving...")
no longer matches `button:has-text('Save')`, so reading the input watcher through the locator waited the full default
timeout. The fake below behaves that way without a browser.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from pro_launch.commands.web.actions import click  # noqa: E402


class PinnedNode:
    """What element_handle() returns: stays on the same node whatever its label becomes."""

    def __init__(self, page):
        self.page = page

    def evaluate(self, script, *_):
        return self.page.delivered if script == click.READ_INPUT_PROBE_JS else None


class RelabelingLocator:
    def __init__(self, page):
        self.page = page

    def _resolve(self):
        if self.page.is_relabeled:
            self.page.stalled_lookups += 1
            raise TimeoutError("Timeout 30000ms exceeded")

    def element_handle(self, timeout=None):
        self._resolve()
        return PinnedNode(self.page)

    def evaluate(self, script, *_):
        self._resolve()
        return None

    def click(self, timeout=None):
        self.page.delivered = 3
        self.page.is_relabeled = True


def test_input_watcher_is_read_from_the_node_that_was_pressed():
    page = SimpleNamespace(url="http://fixture/", delivered=0, is_relabeled=False, stalled_lookups=0)
    args = SimpleNamespace(dom_click=False, target_timeout=None)

    recovery, failure = click.click_with_cover_recovery(page, RelabelingLocator(page), args, {})

    assert failure is None
    assert page.stalled_lookups == 0, "the selector was looked up again after the click"
    assert recovery[click.DELIVERED_INPUT_COUNT_KEY] == 3
