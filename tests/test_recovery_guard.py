import tempfile
import unittest
from pathlib import Path

from polyreversal.recovery_guard import check, validate


class RecoveryGuardTests(unittest.TestCase):
    def test_fresh_database_and_incomplete_state(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(check(Path(directory)/"fresh.sqlite"), [])
        self.assertEqual(validate({"bot_report": {"models": {}}}, {}),
                         ["Incomplete persisted bot state"])

    def test_build_mismatch_rejected(self):
        state = {"bot_checkpoints": {"baseline": {}}, "bot_report": {"models": {}},
                 "bot_build_hash": "old"}
        errors = validate(state, {})
        self.assertIn("Persisted bot build differs from current source", errors)
        self.assertIn("Checkpoint and report variants differ", errors)
