import unittest

from polyreversal.capital_release_audit import audit


def pair(market, ts, qty):
    return [dict(market=market, event_type="fill", action="buy", side=side,
                 timestamp=str(ts), quantity=str(qty)) for side in ("UP", "DOWN")] + [
        dict(market=market, event_type="closed", reason="pair", timestamp=str(ts))]


class CapitalReleaseTests(unittest.TestCase):
    def test_overlapping_delays(self):
        r = audit(pair("a", 10, 2) + pair("b", 15, 3), (0, 10))
        self.assertEqual(r["scenarios"][0]["peak_unavailable_collateral"], 0)
        self.assertEqual(r["scenarios"][1]["peak_unavailable_collateral"], 5)
        self.assertEqual(r["scenarios"][1]["unavailable_collateral_seconds"], 50)

    def test_unbalanced_pair_is_excluded(self):
        rows = pair("a", 10, 2)
        rows[1]["quantity"] = "1"
        r = audit(rows)
        self.assertEqual(r["status"], "insufficient")
        self.assertEqual(r["skipped_incomplete_pairs"], ["a"])

    def test_invalid_delay(self):
        with self.assertRaises(ValueError):
            audit([], (-1,))
