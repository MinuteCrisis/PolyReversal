import unittest
from polyreversal.research import demo
from polyreversal.stopping_dp import evaluate, fit, net_price, trajectories


class StoppingTests(unittest.TestCase):
    def test_fee_direction(self):
        self.assertGreater(net_price(.2, .07, True), .2)
        self.assertLess(net_price(.2, .07, False), .2)

    def test_fit_and_evaluate_on_separate_paths(self):
        rows, outcomes = demo()
        paths = []
        for market, outcome in outcomes.items():
            history = [s for s in rows if s.market == market]
            if history:
                path = trajectories(history, outcome, history[0].end+60, max_gap=1000)
                if path:
                    paths.append(path)
        self.assertTrue(paths)
        table, pooled = fit(paths[:1])
        self.assertTrue(table)
        self.assertTrue(pooled)
        result = evaluate(paths[:1], paths[1:])
        self.assertEqual(result["test"], len(paths)-1)
