import unittest

from polyreversal.hedge_exit_counterfactual import evaluate_trade
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config


def snap(ts, bid=.3):
    return Snapshot('m', 'BTC', ts, 0, 900, Book((Level(.4, 10),), (Level(bid, 10),)),
                    Book((Level(.6, 10),)), .05)


def trade(pnl=-1):
    return {'side': 'UP', 'pnl': pnl, 'fills': [
        {'leg': 'entry', 'ts': 10, 'quantity': 5, 'notional': 1, 'fee': .04}]}


class HedgeExitCounterfactualTests(unittest.TestCase):
    def test_sale_compares_with_actual_winner(self):
        r = evaluate_trade(trade(2), [snap(12), snap(70), snap(72)], 'wait_60', Config(), max_gap=60)
        self.assertEqual(r['status'], 'sold')
        self.assertLess(r['delta'], 0)

    def test_missing_execution_censored(self):
        r = evaluate_trade(trade(), [snap(12), snap(70)], 'wait_60', Config(), max_gap=60)
        self.assertEqual(r['status'], 'censored')

    def test_depth_haircut_prevents_sale(self):
        r = evaluate_trade(trade(), [snap(12), snap(70), snap(72)], 'wait_60', Config(),
                           depth=.25, max_gap=60)
        self.assertEqual(r['status'], 'unchanged')

    def test_hedged_before_trigger_unchanged(self):
        t = trade(1)
        t['fills'].append({'leg': 'hedge', 'ts': 20})
        r = evaluate_trade(t, [snap(12), snap(20)], 'wait_60', Config())
        self.assertEqual(r['status'], 'unchanged')
