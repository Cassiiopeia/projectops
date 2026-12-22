"""The watcher passes the lead on by itself at the handoff point, and never ends up with two leads"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ["PROJECTOPS_HOME"] = tempfile.mkdtemp(prefix="orchestra-handover-")

from orchestra import (early_handover, lead_state, limit_signals, roster, seat, store, successor, successor_claim,  # noqa: E402
                       succession, watcher)

PROFILE = "claude:.claude-b"
NEXT_PROFILE = "claude:.claude"
EFFECTIVE = {"lead.on_limit": "successor", "handoff_at": 90}


def reading(percent):
    return {"profiles": {PROFILE: [{"name": "five_hour", "percent": percent, "resets_at": None, "minutes_left": None}]}}


class HandoverTest(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        run_id = store.create_run("demo", "goal", root, f"demo{self.id()[-20:]}")
        self.run_path = store.run_dir("demo", run_id)
        roster.set_role(self.run_path, "lead", "old-lead", "claude-code", PROFILE, "old-session")
        self.lead = roster.agent_by_id(self.run_path, "old-lead")
        self.starts = []

        def fake_start(run, root, effective, agent, who, task, chosen=None, is_lead_stopped=True):
            self.starts.append(chosen[0])
            return f"new-{len(self.starts)}", chosen[0], None

        for target, name, value in ((successor, "choose", lambda effective, agent: (NEXT_PROFILE, "claude", "sonnet", {})),
                                    (successor, "start", fake_start),
                                    (watcher, "notify", lambda text: True), (watcher, "_send", lambda agent, text: True)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        watcher.process_path().unlink(missing_ok=True)

    def look(self, percent):
        return watcher._hand_over(self.run_path, self.lead, reading(percent), "successor", EFFECTIVE, None)

    def test_one_successor_at_the_handoff_point(self):
        self.assertEqual(self.look(89), [])
        self.assertEqual(len(self.look(95)), 1)
        self.assertEqual(self.look(96), [])
        self.assertEqual(self.starts, [NEXT_PROFILE])
        self.assertEqual(lead_state.read_state(self.run_path)["successor"], NEXT_PROFILE)
        # The old lead's own lead check starts no second one
        check = succession.lead_check(self.run_path, EFFECTIVE, PROFILE, [])
        self.assertEqual(check.action, succession.ACTION_SUCCESSOR_STARTED)

    def test_two_looks_at_once_start_one(self):
        threads = [threading.Thread(target=early_handover.start, args=(self.run_path, None, EFFECTIVE, self.lead))
                   for _ in range(4)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual(len(self.starts), 1)

    def test_only_one_lead_after_the_take(self):
        self.look(95)
        taken = succession.take(self.run_path, "new-1", "claude-code", NEXT_PROFILE, "new-session")
        self.assertIsInstance(taken, succession.Takeover)
        late = succession.take(self.run_path, "late", "claude-code", NEXT_PROFILE, "late-session")
        self.assertEqual(late.code, "not_successor")
        self.assertEqual(seat.holder_entry(self.run_path)["agent_id"], "new-1")
        self.assertIsNone(successor_claim.pending(self.run_path))

    def test_no_second_successor_when_the_old_lead_then_hits_the_limit(self):
        self.look(95)
        verdict = limit_signals.Verdict("limited", "A", {"name": "five_hour", "percent": 100, "resets_at": None})
        watcher._at_limit(self.run_path, self.lead, "lead", verdict, "successor", EFFECTIVE, None, None)
        self.assertEqual(len(self.starts), 1)

    def test_a_watcher_that_is_off_is_said(self):
        problems = watcher.readiness_problems(self.run_path, {"lead.on_limit": "successor", "lead.watch": "on"})
        # Windows 는 watcher 자체가 없어 사유 문구가 다름
        expected = "does not run on Windows" if os.name == "nt" else "not watched"
        self.assertTrue(any(expected in line for line in problems), problems)


if __name__ == "__main__":
    unittest.main()
