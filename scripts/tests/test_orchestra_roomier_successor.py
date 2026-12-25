"""With nobody roomier to pass to, a lead below its handoff point keeps leading and dispatch stays open."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "projectops-extras" / "skills"
                       / "pro-orchestra" / "scripts"))

from orchestra import handoff_points, lead_state, succession  # noqa: E402
from orchestra.config import Effective  # noqa: E402
from orchestra.defaults import DEFAULTS  # noqa: E402
from orchestra.usage import ProfileUsage, WindowUsage  # noqa: E402


def account(alias, used_percent, resets_in_minutes):
    return ProfileUsage(alias, "claude", "ok", (WindowUsage("five_hour", used_percent, resets_in_minutes, None),))


class RoomierSuccessorTest(unittest.TestCase):
    def check(self, other, lead_used=86):
        effective = Effective({**copy.deepcopy(DEFAULTS), "handoff_at": 95}, {})
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(succession, "write_handoff", return_value=Path(folder) / "handoff.md"), \
                mock.patch.object(succession.successor_claim, "pending", return_value=None), \
                mock.patch.object(succession.limit_signals, "saved_minutes_left", return_value=5), \
                mock.patch.object(handoff_points, "is_due", return_value=True):
            answer = succession.lead_check(Path(folder), effective, "mine", [account("mine", lead_used, 240), other],
                                           has_model_data=False)
            return answer, lead_state.read_state(Path(folder))

    def test_fuller_account_resetting_sooner_is_not_chosen(self):
        answer, pause = self.check(account("other", 91, 150))
        self.assertEqual(answer.action, succession.ACTION_CONTINUE)
        self.assertIsNone(pause)
        self.assertIn("Earliest window reset: other", answer.message)

    def test_roomier_account_still_takes_over(self):
        self.assertEqual(self.check(account("other", 40, 200))[0].successor, "other")

    def test_past_its_point_with_nobody_waits(self):
        self.assertEqual(self.check(account("other", 97, 150), lead_used=96)[0].action, succession.ACTION_SAVE_AND_WAIT)


if __name__ == "__main__":
    unittest.main()
