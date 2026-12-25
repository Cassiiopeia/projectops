"""A closed session whose own wait job still runs is at work, not closed."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "projectops-extras" / "skills"
                       / "pro-orchestra" / "scripts"))

from orchestra import app_state, watcher, worker_watch  # noqa: E402


class ClosedOwnersTest(unittest.TestCase):
    def test_waiting_worker_is_not_reported(self):
        task = {"id": "t1", "status": "running", "agent_id": "a1"}
        with mock.patch.object(app_state.ledger, "list_tasks", return_value=[task]), \
                mock.patch.object(app_state, "closed_ids", return_value={"a1"}), \
                mock.patch.object(app_state, "reset_waiting_ids", return_value=set()), \
                mock.patch.object(app_state.stops, "is_stopped", return_value=False), \
                mock.patch.object(app_state, "waiting_for", side_effect=["waiting for wait job j1 for 5 min", None]):
            self.assertEqual(app_state.closed_owners(Path("run")), [])
            self.assertEqual(app_state.closed_owners(Path("run")), [(task, "a1")])

    def test_worker_told_to_rest_is_quiet_until_the_time(self):
        task = {"id": "t1", "status": "running", "agent_id": "a1"}
        with mock.patch.object(app_state.ledger, "list_tasks", return_value=[task]), \
                mock.patch.object(app_state, "closed_ids", return_value={"a1"}), \
                mock.patch.object(app_state, "reset_waiting_ids", return_value=set()), \
                mock.patch.object(app_state.stops, "is_stopped", return_value=False), \
                mock.patch.object(app_state, "waiting_for", return_value=None), \
                mock.patch.object(app_state.store, "read_json", side_effect=[
                    {"rest_until": {"a1": "2999-01-01T00:00:00+09:00"}}, {"rest_until": {"a1": "2000-01-01T00:00:00+09:00"}}]):
            self.assertEqual(app_state.closed_owners(Path("run")), [])
            self.assertEqual(app_state.closed_owners(Path("run")), [(task, "a1")])

    def test_closed_session_is_told_again_only_after_progress(self):
        task = {"id": "t1", "status": "running", "agent_id": "a1", "last_seen": "1"}
        state, told = {}, []
        with mock.patch.object(watcher.ledger, "list_tasks", return_value=[task]), \
                mock.patch.object(watcher.store, "read_json", side_effect=lambda *_: state), \
                mock.patch.object(watcher, "_change_state", side_effect=lambda _path, change: change(state)), \
                mock.patch.object(watcher, "_say_once", side_effect=lambda _run, key, _text: (
                    told.append(key), state.setdefault("said", []).append(key))), \
                mock.patch.object(watcher.worker_watch, "mark_told"), \
                mock.patch.object(watcher.app_state, "closed_words", return_value=""), \
                mock.patch.object(watcher.app_state, "closed_owners") as owners:
            for seen_closed in (True, False, True):
                owners.return_value = [(task, "a1")] if seen_closed else []
                watcher._say_closed_owners(Path("run"))
            self.assertEqual(len(told), 1)
            task["last_seen"] = "2"
            watcher._say_closed_owners(Path("run"))
            self.assertEqual(len(told), 2)

    def test_idle_worker_is_told_as_not_reported(self):
        task = {"id": "t1", "status": "running", "agent_id": "a1", "last_step": "tests written"}
        with mock.patch.object(worker_watch.app_state, "waiting_for", return_value=None), \
                mock.patch.object(worker_watch.app_state, "reset_waiting_ids", return_value=set()), \
                mock.patch.object(worker_watch.app_state, "told_to_rest_ids", return_value=set()), \
                mock.patch.object(worker_watch.app_state, "closed_ids", return_value=set()), \
                mock.patch.object(worker_watch, "_has_worker_ended", return_value=True):
            key, words = worker_watch.event_of(Path("run"), task)
        self.assertEqual(key, "ended:0")
        self.assertIn("has not reported", words)
        self.assertIn("tests written", words)


if __name__ == "__main__":
    unittest.main()
