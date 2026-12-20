import unittest
from concurrent.futures import ProcessPoolExecutor

from polyreversal.plan_grid import plan_candidates
from polyreversal.pnl_optimizer import search, _init_worker, _worker_evaluate
from polyreversal.research import demo
from polyreversal.simulator import Config, Simulator


class PlanGridTests(unittest.TestCase):
    def test_full_grid(self):
        grid = list(plan_candidates())
        self.assertEqual(len(grid), 192)
        self.assertEqual({c.entry for c in grid}, {.1, .15, .2, .25, .3, .35, .4})
        self.assertEqual({c.pair_target for c in grid}, {.4, .5, .6, .7, .8, .9, .95})
        self.assertEqual({c.min_remaining for c in grid}, {180, 300, 480, 600})
        self.assertEqual(len(set(grid)), len(grid))

    def test_empty_data(self):
        self.assertEqual(search([], {}, {}, configurations=plan_candidates())["status"],
                         "insufficient_intervals")

    def test_worker_matches_serial(self):
        rows, outcomes = demo()
        from polyreversal.pnl_optimizer import compact
        days = max(1, (max(s.end for s in rows)-min(s.start for s in rows))/86400)
        expected = compact(Simulator().run(rows, outcomes), days)
        with ProcessPoolExecutor(max_workers=2, initializer=_init_worker,
                                 initargs=(rows, outcomes, {})) as pool:
            self.assertEqual(pool.submit(_worker_evaluate, Config()).result(), expected)
