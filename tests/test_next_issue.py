"""The end line of an issue names the next slot."""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nd  # noqa: E402


class NextIssue(unittest.TestCase):
    def line(self, hour, minute):
        return nd.next_issue_line(dt.datetime(2026, 12, 25, hour, minute, tzinfo=nd.KYIV))

    def test_morning_points_to_the_evening(self):
        self.assertIn("сьогодні близько 19:00", self.line(7, 52))

    def test_evening_points_to_the_next_morning(self):
        self.assertIn("завтра близько 08:00", self.line(18, 53))


if __name__ == "__main__":
    unittest.main()
