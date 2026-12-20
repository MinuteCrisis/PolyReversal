import unittest
from polyreversal.net_return_regression import evaluate


def dataset():
    return [{"market": str(i), "start": i*100, "ts": i*100+1,
             "available": i*100+50, "pnl": 1 if i%2 else -1,
             "features": {"entry_price": .1 if i%2 else .3}} for i in range(40)]


class NetReturnTests(unittest.TestCase):
    def test_test_labels_do_not_select_policy(self):
        a = dataset()
        b = [{**r, "pnl": 500 if r["start"] >= 3200 else r["pnl"]} for r in a]
        x, y = evaluate(a), evaluate(b)
        self.assertEqual((x["penalty"], x["threshold"]), (y["penalty"], y["threshold"]))
        self.assertEqual(x["validation"], y["validation"])

    def test_late_labels_purged(self):
        rows = dataset()
        rows[0]["available"] = 999999
        self.assertEqual(evaluate(rows)["train"], evaluate(dataset())["train"]-1)

    def test_first_signal_per_market(self):
        rows = dataset()
        rows.append({**rows[-1], "ts": rows[-1]["ts"]+1, "pnl": 999})
        self.assertEqual(evaluate(rows), evaluate(dataset()))
