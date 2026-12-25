"""The lead is not passed to an account that is fuller and resets no sooner."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "projectops-extras" / "skills"
                       / "pro-orchestra" / "scripts"))

from orchestra import succession_policy as policy  # noqa: E402


def account(used_percent, resets_in_minutes):
    window = SimpleNamespace(used_percent=used_percent, resets_in_minutes=resets_in_minutes)
    return SimpleNamespace(five_hour=window, is_go_for=lambda model: True)


class RoomierSuccessorTest(unittest.TestCase):
    def test_fuller_account_needs_a_sooner_reset(self):
        lead = policy.Lead("a", account(86, 60), "claude", None, is_model_explicit=False)
        self.assertFalse(policy.is_roomier_than_lead(account(91, 120), lead, True))
        self.assertTrue(policy.is_roomier_than_lead(account(91, 10), lead, True))
        self.assertTrue(policy.is_roomier_than_lead(account(40, 200), lead, True))


if __name__ == "__main__":
    unittest.main()
