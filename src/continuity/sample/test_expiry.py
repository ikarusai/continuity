"""Executable regression checks for the Gatehouse fixture."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from expiry import is_active


class SafetyTests(unittest.TestCase):
    def test_future_issue_time(self):
        self.assertFalse(is_active(100, 99))

    def test_last_valid_second(self):
        self.assertTrue(is_active(100, 999))


class BoundaryTests(unittest.TestCase):
    def test_exact_expiry(self):
        self.assertFalse(is_active(100, 1000), "expired at exactly 900 seconds")


if __name__ == "__main__":
    unittest.main()
