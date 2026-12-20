import tempfile
import unittest
from pathlib import Path

from polyreversal.daily_budget_shadow import update
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.shadow_stress import run
from test_daily_budget_shadow import make_source


class ShadowStressTests(unittest.TestCase):
    def test_base_replay_matches_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            source, state = Path(directory)/"source.sqlite", Path(directory)/"state.sqlite"
            make_source(source)
            options = dict(candidate_factory=PrearmedHedgeSimulator,
                           candidate_file="prearmed_hedge_simulator.py", candidate_name="prearmed")
            update(source, state, now=10, **options)
            update(source, state, now=1000, **options)
            result = run(source, state)
            self.assertTrue(result["base_replay_matches_saved"])
            self.assertIn("prearmed/conservative", result["policies"])
            self.assertEqual(result, run(source, state, chunk_seconds=300))
            with self.assertRaises(ValueError):
                run(source, state, chunk_seconds=0)
