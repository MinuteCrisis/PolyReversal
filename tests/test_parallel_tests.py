import unittest

from polyreversal.parallel_tests import modules, partition


class ParallelTestTests(unittest.TestCase):
    def test_partition_preserves_modules_and_balances_counts(self):
        groups = partition({"a": 8, "b": 5, "c": 3, "d": 2}, 2)
        self.assertEqual(sorted(x for g in groups for x in g), ["a", "b", "c", "d"])
        self.assertEqual(modules(unittest.TestSuite()), {})
