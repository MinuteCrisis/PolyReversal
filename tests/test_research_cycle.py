import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal.research_cycle import cycle


class ResearchCycleTests(unittest.TestCase):
    def test_censored_signals_are_excluded_and_history_is_appended(self):
        audit = {"status": "evaluated", "start": 0, "overall": {"eligible_signals": 1},
                 "by_coin": {}, "signals": [
            {"market": "a", "coin": "BTC", "signal_ts": 10, "available": 20,
             "features": {"entry_price": .2, "remaining": .5}, "pnl": -1},
            {"market": "b", "coin": "ETH", "signal_ts": 11, "status": "incomplete_path"}]}
        with tempfile.TemporaryDirectory() as d, patch("polyreversal.research_cycle.run", return_value=audit):
            output = Path(d)/"cycle.json"
            result = cycle("unused", output, prior=1)
            self.assertEqual(result["causal_policy"]["signals"], 1)
            self.assertEqual(result["causal_policy"]["selected"], 0)
            self.assertEqual(json.loads(output.read_text())["audit"]["eligible_signals"], 1)
            cycle("unused", output, prior=1)
            self.assertEqual(len(output.with_suffix(".jsonl").read_text().splitlines()), 2)
