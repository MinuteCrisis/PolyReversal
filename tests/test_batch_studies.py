import tempfile
import unittest
from pathlib import Path

from polyreversal.batch_studies import jobs


class BatchStudyTests(unittest.TestCase):
    def test_distinct_outputs_and_duplicate_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory)/"a.sqlite", Path(directory)/"b.sqlite"
            tasks = jobs([a, b], directory)
            self.assertEqual(len(tasks), 2)
            self.assertNotEqual(tasks[0][1], tasks[1][1])
            with self.assertRaises(ValueError):
                jobs([a, a], directory)
