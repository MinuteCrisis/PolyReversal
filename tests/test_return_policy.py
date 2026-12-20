import unittest
from polyreversal.return_policy import evaluate


def signal(market, ts, available, pnl):
    return dict(market=market, coin="BTC", ts=ts, available=available, pnl=pnl,
                features={"remaining": .7, "entry_price": .2})


class ReturnPolicyTests(unittest.TestCase):
    def test_no_future_labels_and_first_signal_only(self):
        rows = [signal("a", 1, 10, 2), signal("b", 2, 11, -100),
                signal("c", 12, 20, 1), signal("c", 13, 21, 100)]
        result = evaluate(rows, prior=1)
        self.assertEqual(result["signals"], 3)
        self.assertFalse(result["decisions"][1]["take"])
        self.assertEqual(result["decisions"][1]["settled_training_signals"], 0)
        self.assertEqual(result["decisions"][2]["settled_training_signals"], 2)

    def test_future_label_cannot_change_earlier_decision(self):
        a = [signal("a", 1, 10, 2), signal("b", 11, 30, -100)]
        b = [signal("a", 1, 10, 2), signal("b", 11, 30, 100)]
        self.assertEqual(evaluate(a, 1)["decisions"], evaluate(b, 1)["decisions"])
