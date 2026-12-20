import unittest

from polyreversal.exit_grid_study import presets, rank_blocks


class ExitGridStudyTests(unittest.TestCase):
    def test_grid_contains_hold_and_nine_exits(self):
        grid = presets()
        self.assertEqual(len(grid), 10)
        self.assertIn("hold", grid)
        self.assertEqual(grid["sell_0.05_60"]["max_wait"], 60)

    def test_ranking_uses_training_blocks_and_reports_fallback(self):
        def block(a, b, n):
            def row(p):
                return {"net_profit": p, "trades": n, "max_drawdown_settled": 0}
            return {"policies": {"hold/conservative": row(a), "sell/conservative": row(b)}}
        data = {"status": "evaluated", "blocks": {"early": block(0, 2, 3),
                "middle": block(0, 2, 3), "late": block(10, -10, 3)}}
        self.assertEqual(rank_blocks(data)["selected"], "sell")
        data["blocks"]["early"] = block(0, 2, 1)
        data["blocks"]["middle"] = block(0, 2, 1)
        self.assertTrue(rank_blocks(data)["fallback_used"])
