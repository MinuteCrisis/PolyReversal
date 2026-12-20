import unittest
from types import SimpleNamespace
from unittest.mock import patch

from polyreversal import sequence_monitor, sequential_research


class SequenceMonitorDiagnosticTests(unittest.TestCase):
    def test_bad_book_is_explicitly_diagnostic(self):
        history = [SimpleNamespace(market="bad", up=SimpleNamespace(asks=[1]),
                                   down=SimpleNamespace(asks=[]))]
        def forward(artifact, db):
            sequential_research.candidates(history)
            return {"status": "evaluated"}
        with patch.object(sequential_research, "candidates", side_effect=IndexError), \
                patch.object(sequence_monitor, "forward", side_effect=forward):
            result = sequence_monitor.diagnostic_forward({}, "unused")
        self.assertEqual(result["status"], "diagnostic_incomplete_books_excluded")
        self.assertEqual(result["excluded_markets"], ["bad"])

    def test_unrelated_index_error_is_not_hidden(self):
        history = [SimpleNamespace(market="ok", up=SimpleNamespace(asks=[1]),
                                   down=SimpleNamespace(asks=[1]))]
        def forward(artifact, db):
            return sequential_research.candidates(history)
        with patch.object(sequential_research, "candidates", side_effect=IndexError), \
                patch.object(sequence_monitor, "forward", side_effect=forward):
            with self.assertRaises(IndexError):
                sequence_monitor.diagnostic_forward({}, "unused")
