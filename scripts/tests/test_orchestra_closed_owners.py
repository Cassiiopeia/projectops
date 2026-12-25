"""A closed session whose own wait job still runs is at work, not closed."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "projectops-extras" / "skills"
                       / "pro-orchestra" / "scripts"))

from orchestra import app_state  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
