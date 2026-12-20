import unittest
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config
from polyreversal.target_selection import TARGETS, buy_cost, evaluate, label, signal_features


def book(price, size=100):
    return Book((Level(price, size),))


def snap(ts, up=.2, down=.75):
    return Snapshot("m", "BTC", ts, 0, 900, book(up), book(down), .05)


class TargetSelectionTests(unittest.TestCase):
    def test_cost_requires_full_depth(self):
        self.assertIsNone(buy_cost(book(.2, 1), 2, .3, .05))
        self.assertIsNone(buy_cost(book(.2), 2, .19, .05))
        self.assertAlmostEqual(buy_cost(book(.2), 2, .3, .05), .416)

    def test_hedge_and_settlement_labels(self):
        history = [snap(0), snap(2), snap(4, down=.3), snap(6, down=.3), snap(899)]
        result = label(history, "DOWN", 960, max_gap=1000)
        self.assertTrue(result["filled"])
        self.assertGreater(result["pnl"][.8], 0)
        missed = [snap(0), snap(2), snap(4), snap(899)]
        self.assertLess(label(missed, "DOWN", 960, max_gap=1000)["pnl"][.8], 0)
        self.assertIsNone(label(history, "DOWN", 960, max_gap=15))

    def test_transient_hedge_quote_cannot_fill_before_latency(self):
        history = [snap(0), snap(2), snap(4, down=.3), snap(6, down=.75), snap(899)]
        result = label(history, "DOWN", 960, max_gap=1000)
        self.assertLess(result["pnl"][.8], 0)

    def test_unfilled_entry_and_features_are_causal(self):
        history = [snap(0), snap(2, up=.3), snap(899)]
        result = label(history, "UP", 960, max_gap=1000)
        self.assertFalse(result["filled"])
        self.assertTrue(all(v == 0 for v in result["pnl"].values()))
        self.assertEqual(signal_features(history, 0, "UP", Config()),
                         signal_features([history[0], snap(2, down=.1)], 0, "UP", Config()))

    def test_only_settled_labels_train_selector(self):
        rows = [{"market": str(i), "ts": i, "available": i+10, "features": (0, 0),
                 "pnl": dict.fromkeys(TARGETS, 1 if i < 10 else -1)} for i in range(12)]
        result = evaluate(rows, prior=1)
        self.assertEqual(result["warmup_excluded"], 10)
        self.assertEqual(result["eligible"], 2)
        self.assertEqual(result["policy_pnl"], -2)
