"""A worker stopped at its usage limit is marked, freed and handed out again once its account has room"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ["PROJECTOPS_HOME"] = tempfile.mkdtemp(prefix="orchestra-limit-")

from orchestra import ledger, limit_signals, limit_stops, store, usage, watcher  # noqa: E402

PROFILE = "claude:.claude-b"


class LimitStopTest(unittest.TestCase):
    def test_marked_then_named_for_dispatch_after_the_reset(self):
        root = Path(tempfile.mkdtemp())
        run = store.run_dir("demo", store.create_run("demo", "goal", root, "demolimit"))
        ledger.add(run, "a task", "implement", ["x"])
        ledger.claim(run, "t1", "worker", "w1", "claude-code", PROFILE, "claude:sonnet", 15)
        agent = SimpleNamespace(agent_id="w1", profile=PROFILE, transcript=None, worktree="/tmp/w1")
        task = ledger.list_tasks(run)[0]
        verdict = limit_signals.Verdict("limited", "A", {"name": "five_hour", "percent": 100, "resets_at": None})
        with mock.patch.object(watcher, "notify", lambda text: True):
            watcher._at_limit(run, agent, "t1", verdict, "tell", {}, None, task)
        self.assertEqual(ledger.list_tasks(run)[0]["status"], "interrupted")

        for go, is_free in (([], False), ([{"alias": PROFILE}], True)):
            with mock.patch.object(usage, "pick", lambda model: {"candidates": go}), mock.patch.object(usage, "status", lambda: []):
                rows = limit_stops.rows(run)
            self.assertEqual(rows[0]["is_free"], is_free)
        self.assertIn(f"dispatch t1 --profile {PROFILE}", limit_stops.next_step(rows))
        ledger.claim(run, "t1", "worker", "w2", "claude-code", PROFILE, "claude:sonnet", 15)
        self.assertNotIn("limit_stop", ledger.list_tasks(run)[0])


if __name__ == "__main__":
    unittest.main()
