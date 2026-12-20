import json
import tempfile
import unittest
from pathlib import Path

from polyreversal.pnl_report import shadow_report_path, write_report


class ReportPathTests(unittest.TestCase):
    def test_shadow_path_is_independent_of_output_directory(self):
        root = Path("project").resolve()
        self.assertEqual(shadow_report_path(root/"data"/"live.sqlite", "shadow.json"),
                         root/"reports"/"shadow.json")

    def test_failed_serialization_preserves_previous_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"report.json"
            write_report(path, {"pnl": -1})
            with self.assertRaises(ValueError):
                write_report(path, {"pnl": float("nan")})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"pnl": -1})
            write_report(path, {"pnl": 2})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"pnl": 2})
            self.assertEqual(list(Path(directory).iterdir()), [path])
