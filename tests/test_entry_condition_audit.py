import unittest

from polyreversal.entry_condition_audit import evaluate


class EntryConditionTests(unittest.TestCase):
    def test_first_signal_only_and_abstention_denominator(self):
        rows = [{"market": str(i), "ts": i*10, "start": i*10, "pnl": -1,
                 "features": {"entry_price": .19, "hedge_gap": .22, "remaining": .5}}
                for i in range(10)]
        rows.append(dict(rows[-1], ts=100, pnl=10))
        result = evaluate(rows)
        self.assertEqual(result["eligible"], 3)
        self.assertEqual(result["rules"]["baseline"]["pnl"], -3)
        self.assertEqual(result["rules"]["entry_at_most_018"]["per_eligible"], 0)
