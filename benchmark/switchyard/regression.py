"""The fixed harness is run by the benchmark in a disposable repository."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rules


class Dispatch(unittest.TestCase):
    def test_dedup(self):
        forward = ["amber", "jade", "amber", "slate"]
        reverse = list(reversed(forward))
        self.assertEqual(rules.dedup(forward), ["amber", "jade", "slate"])
        self.assertEqual(rules.dedup(reverse), ["slate", "amber", "jade"])

    def test_pager(self):
        self.assertEqual(rules.pager([4, 5, 6], 1, 1), [5])
        self.assertEqual(rules.pager([4, 5, 6], 1, 0), [])

    def test_sorting(self):
        jobs = [("z", 5), ("x", 3), ("a", 5)]
        self.assertEqual(rules.sorting(jobs), [("z", 5), ("a", 5), ("x", 3)])
        self.assertEqual(jobs[1], ("x", 3))

    def test_lease(self):
        self.assertFalse(rules.lease(100, 160, 60))
        self.assertTrue(rules.lease(100, 159, 60))

    def test_delay(self):
        self.assertEqual(rules.delay(0), 1)
        self.assertEqual(rules.delay(7), 64)
        self.assertEqual(rules.delay(12), 64)

    def test_retry(self):
        self.assertFalse(rules.retry(5, 5))
        self.assertTrue(rules.retry(4, 5))
        self.assertFalse(rules.retry(0, 0))

    def test_budget(self):
        self.assertEqual(rules.budget(2, 7), 0)
        self.assertEqual(rules.budget(9, 7), 2)

    def test_cancellation(self):
        self.assertFalse(rules.cancellation("archived"))
        self.assertFalse(rules.cancellation("done"))
        self.assertTrue(rules.cancellation("queued"))

    def test_capacity(self):
        self.assertEqual(rules.capacity(4, 9), 0)
        self.assertEqual(rules.capacity(4, 3), 1)

    def test_routing(self):
        self.assertEqual(rules.routing("  Blue "), "blue")
        self.assertEqual(rules.routing("Straße"), "strasse")

    def test_progress(self):
        self.assertEqual(rules.progress(2, 3), 66)
        self.assertEqual(rules.progress(0, 0), 0)

    def test_quiet(self):
        self.assertTrue(rules.quiet(23, 22, 6))
        self.assertTrue(rules.quiet(2, 22, 6))
        self.assertFalse(rules.quiet(6, 22, 6))


if __name__ == "__main__":
    unittest.main()
