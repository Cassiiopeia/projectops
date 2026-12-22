"""Wait after a click without an expectation: leave early once the screen has changed and gone quiet (#1400)."""
from __future__ import annotations

# Longest wait; also the wait when nothing visibly changes (SPAs change the URL late)
MAXIMUM_WAIT_MILLISECONDS = 800
POLL_MILLISECONDS = 100
# A changed screen must stay the same this long, with no request in flight, to count as done
QUIET_MILLISECONDS = 300
TRACKED_RESOURCE_TYPES = ("document", "fetch", "xhr")


class RequestWatch:
    """Count page requests still in flight. Start before the press so its own requests are seen."""

    def __init__(self, page):
        self.page = page
        self.pending: set = set()
        self.handlers = (("request", self._started), ("requestfinished", self._ended), ("requestfailed", self._ended))
        for event, handler in self.handlers:
            page.on(event, handler)

    def _started(self, request) -> None:
        if request.resource_type in TRACKED_RESOURCE_TYPES:
            self.pending.add(request)

    def _ended(self, request) -> None:
        self.pending.discard(request)

    def close(self) -> None:
        for event, handler in self.handlers:
            self.page.remove_listener(event, handler)


def wait_for_screen_to_settle(page, read_state, before_state, watch: RequestWatch) -> None:
    """Return when the state differs from before and has been quiet for QUIET_MILLISECONDS, else at the maximum."""
    waited, quiet, previous = 0, 0, None
    while waited < MAXIMUM_WAIT_MILLISECONDS:
        page.wait_for_timeout(POLL_MILLISECONDS)
        waited += POLL_MILLISECONDS
        current = read_state()
        is_quiet = current == previous and current != before_state and not watch.pending
        quiet = quiet + POLL_MILLISECONDS if is_quiet else 0
        if quiet >= QUIET_MILLISECONDS:
            return
        previous = current
