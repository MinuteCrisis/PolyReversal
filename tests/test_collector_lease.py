import tempfile
import unittest
import subprocess
import sys
from pathlib import Path

from polyreversal.collector_lease import acquire
from polyreversal.store import Store
from polyreversal.supervisor import exclusive


class CollectorLeaseTests(unittest.TestCase):
    def test_process_lock_blocks_competitor_until_released(self):
        code = ("import sys\n"
                "from polyreversal.supervisor import exclusive\n"
                "try:\n"
                "    with exclusive(sys.argv[1]): pass\n"
                "except RuntimeError:\n"
                "    sys.exit(7)\n")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"collector.lock"
            with exclusive(path):
                result = subprocess.run([sys.executable, "-c", code, str(path)], check=False)
                self.assertEqual(result.returncode, 7)
            result = subprocess.run([sys.executable, "-c", code, str(path)], check=False)
            self.assertEqual(result.returncode, 0)

    def test_duplicate_cannot_clear_stop_or_claim_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"paper.sqlite"
            first, second = Store(path), Store(path)
            try:
                acquire(first, 100)
                first.set_setting("predictor_stop", True)
                with self.assertRaises(RuntimeError):
                    acquire(second, 110)
                self.assertTrue(first.setting("predictor_stop"))
                self.assertEqual(first.setting("predictor_heartbeat"), 100)
                acquire(second, 191)
                self.assertFalse(first.setting("predictor_stop"))
                self.assertEqual(first.setting("predictor_heartbeat"), 191)
            finally:
                first.close()
                second.close()

    def test_future_heartbeat_blocks_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"paper.sqlite")
            try:
                acquire(store, 100)
                with self.assertRaises(RuntimeError):
                    acquire(store, 90)
            finally:
                store.close()
