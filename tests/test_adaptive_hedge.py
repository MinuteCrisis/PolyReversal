import unittest
from polyreversal.adaptive_hedge_simulator import AdaptiveHedgeSimulator, scheduled_target
from polyreversal.simulator import Simulator, Config
from polyreversal.models import Book, Level, Snapshot


class AdaptiveHedgeTests(unittest.TestCase):
    def test_schedule_preserves_positive_margin(self):
        self.assertEqual([scheduled_target(.8, t) for t in (0, 60, 120, 180)],
                         [.8, .9, .95, .97])
        self.assertEqual(scheduled_target(.99, 200), .99)

    def test_fixed_mode_matches_original(self):
        def book(p):
            return Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t,a,b in [(10,.2,.8),(12,.2,.8),(20,.8,.2),(22,.8,.2)]]
        sim = AdaptiveHedgeSimulator(Config())
        sim.relax = False
        args = dict(as_of=1000, resolution_times={"m":960}, audit=True)
        self.assertEqual(sim.run(rows, {"m":"UP"}, **args),
                         Simulator(Config()).run(rows, {"m":"UP"}, **args))

    def test_later_smaller_margin_can_complete_pair(self):
        def book(p):
            return Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t,a,b in [(10,.2,.8),(12,.2,.8),(140,.28,.72),(142,.28,.72)]]
        args = dict(as_of=1000, resolution_times={"m":960})
        adaptive = AdaptiveHedgeSimulator().run(rows, {"m":"DOWN"}, **args)
        fixed = Simulator().run(rows, {"m":"DOWN"}, **args)
        self.assertTrue(adaptive["trade_details"][0]["completed_pair"])
        self.assertFalse(fixed["trade_details"][0]["completed_pair"])
