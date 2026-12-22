"""The handoff point follows the profile and its plan, and a window filling fast hands over early"""
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra import handoff_points  # noqa: E402


class HandoffPointTest(unittest.TestCase):
    def point(self, settings, provider="claude", plan="Max 5x"):
        return handoff_points.point_of(settings, "claude:.claude-b", provider, plan)

    def test_plan_sizes(self):
        self.assertEqual(self.point({}), (95, None))
        self.assertEqual(self.point({}, plan="Pro"), (90, None))
        self.assertEqual(self.point({}, "codex", "Pro"), (95, None))
        percent, note = self.point({}, plan=None)
        self.assertEqual(percent, 90)
        self.assertIn("cannot be read", note)

    def test_the_owners_numbers_win(self):
        self.assertEqual(self.point({"handoff_at": 80})[0], 80)
        self.assertEqual(self.point({"handoff_at": 80, "handoff_at_by_profile": {"claude:.claude-b": 85}})[0], 85)

    def test_due_by_percent_or_speed(self):
        settings = {"handoff_minutes_left": 15}
        self.assertTrue(handoff_points.is_due(settings, 95, None, 95))
        self.assertTrue(handoff_points.is_due(settings, 85, 10, 95))
        self.assertFalse(handoff_points.is_due(settings, 40, 10, 95))


if __name__ == "__main__":
    unittest.main()
