"""A new order passes after a worker's report; a bare acknowledgement is still refused."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra import messages  # noqa: E402

AFTER_REPORT = [{"sender": "worker", "receiver": "lead", "kind": "report"}]


def _refusals(kind: str, text: str) -> list:
    message = messages._Message("lead", "worker", kind, "t1", text)
    found = (messages._reply_refusal(message, AFTER_REPORT, False),
             messages._acknowledgement_refusal(message, True, False))
    return [refusal.code for refusal in found if refusal]


def test_order_after_report_passes_and_acknowledgement_is_refused():
    assert _refusals(messages.KIND_ORDER, "Also handle issue 1762 before reporting again.") == []
    assert _refusals(messages.KIND_ORDER, "got it") == ["ack_not_sent"]
    assert _refusals(messages.KIND_ANSWER, "Thanks for the report, noted.") == ["no_reply_expected"]
