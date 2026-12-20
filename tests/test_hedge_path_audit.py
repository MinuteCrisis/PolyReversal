import unittest
from dataclasses import replace

from polyreversal.hedge_path_audit import inspect
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config


def snap(ts, ask, size=10):
    return Snapshot('m', 'BTC', ts, 0, 900, Book((Level(.2, 10),)),
                    Book((Level(ask, size),)), .05)


def trade():
    return {'side': 'UP', 'fills': [{'leg': 'entry', 'ts': 10, 'quantity': 5,
                                     'notional': 1, 'fee': .04}]}


class HedgePathAuditTests(unittest.TestCase):
    def test_no_cross_and_best_cost(self):
        r = inspect(trade(), [snap(12, .85), snap(20, .82)], Config())
        self.assertEqual(r['status'], 'no_observed_crossing')
        self.assertGreater(r['best_full_depth_pair_cost_per_share'], 1)

    def test_partial_cross_is_not_full_depth(self):
        r = inspect(trade(), [snap(12, .4, 2)], Config())
        self.assertEqual(r['status'], 'partial_depth_crossing')
        self.assertIsNone(r['best_full_depth_pair_cost_per_share'])

    def test_full_cross_and_stop_at_hedge(self):
        t = trade()
        t['fills'].append({'leg': 'hedge', 'ts': 20})
        r = inspect(t, [snap(12, .4), snap(20, .5), snap(30, .1)], Config())
        self.assertEqual(r['status'], 'full_depth_crossing')
        self.assertEqual(r['observations'], 2)

    def test_missing_entry(self):
        self.assertEqual(inspect({}, [], Config())['status'], 'missing_entry')
