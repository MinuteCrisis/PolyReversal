import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from polyreversal import fixed_portfolio_eval
from polyreversal.entry_price_study import run


class EntryPriceStudyTests(unittest.TestCase):
    def test_recorded_fees_default_and_registry_unchanged(self):
        original = fixed_portfolio_eval.PRESETS.copy()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"source.sqlite"
            with closing(sqlite3.connect(path)):
                pass
            with patch("polyreversal.entry_price_study.portfolios.evaluate",
                       return_value={"status": "evaluated"}) as evaluate:
                result = run(path)
            self.assertEqual(evaluate.call_args.kwargs["fee_scenario"], "recorded")
            self.assertEqual(evaluate.call_args.kwargs["preset_options"]["entry_12"]["entry"], .12)
            self.assertEqual(fixed_portfolio_eval.PRESETS, original)
            self.assertEqual(result["status"], "evaluated")
