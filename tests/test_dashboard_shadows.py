import json
import tempfile
import unittest
from pathlib import Path

from polyreversal.dashboard_shadows import read


class DashboardShadowTests(unittest.TestCase):
    def test_fresh_stale_and_missing_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"prearmed-hedge-shadow.json"
            path.write_text(json.dumps({"start": 10, "watermark": 100,
                                        "models": {"prearmed": {"ending": 27}}}), encoding="utf-8")
            reports = read(directory, 110)
            self.assertFalse(reports["prearmed-hedge-shadow"]["stale"])
            self.assertEqual(reports["daily-budget-shadow"]["status"], "unavailable")
            self.assertTrue(read(directory, 400)["prearmed-hedge-shadow"]["stale"])
