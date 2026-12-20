import tempfile
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal.supervisor import active, commands, exclusive, settings, stop_command, check_dashboard_port, check_shadow_locks
from polyreversal.predictor_data import validate_reference


class SupervisorTests(unittest.TestCase):
    def test_shadow_lock_preflight(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/"source.sqlite"
            lock = Path(folder)/"prearmed-hedge-shadow.lock"
            check_shadow_locks(db)
            with exclusive(lock):
                with self.assertRaisesRegex(RuntimeError, "Paper shadow already running"):
                    check_shadow_locks(db)
            check_shadow_locks(db)

    def test_dashboard_port_preflight(self):
        with self.assertRaises(ValueError):
            check_dashboard_port(0)
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            with self.assertRaises(RuntimeError):
                check_dashboard_port(port)
        check_dashboard_port(port)

    def test_running_lease_blocks_duplicate(self):
        self.assertTrue(active({"bot_status": "running", "bot_heartbeat": 99}, 100))
        self.assertFalse(active({"bot_status": "stopped", "bot_heartbeat": 99}, 100))
        self.assertFalse(active({"predictor_status": "running", "predictor_heartbeat": 0}, 200))

    def test_commands_are_paper_only(self):
        c = commands("data/test.sqlite", 8765, "sequence.json", "both")
        self.assertIn("polyreversal.ptb_observer", c["ptb_observer"])
        self.assertEqual(c["ptb_observer"][-4:], ["--interval", "60", "--recent", "0"])
        self.assertNotIn("ptb_observer", commands("data/test.sqlite", 8765, None, research_interval=0))
        self.assertIn("--continuous", c["collector"])
        self.assertEqual(c["collector"][-2:], ["--reference", "both"])
        self.assertIn("--external-feed", c["bot"])
        self.assertIn("--research-shadows", c["bot"])
        self.assertIn("--sequence", c["bot"])
        self.assertIn("--stop", stop_command("bot", "data/test.sqlite"))
        for name in ("daily_budget_shadow", "adaptive_hedge_shadow", "prearmed_hedge_shadow",
                     "prearmed_budget_shadow"):
            self.assertIn("--interval", c[name])
            self.assertIn("--state", c[name])
            self.assertIn("--output", c[name])

    def test_reference_credentials_are_required_only_for_chainlink(self):
        with patch.dict("os.environ", {}, clear=True):
            validate_reference("binance")
            validate_reference("none")
            with self.assertRaises(ValueError):
                validate_reference("both")
        with patch.dict("os.environ", dict.fromkeys(
                ("POLY_API_KEY", "POLY_API_SECRET", "POLY_API_PASSPHRASE", "CHAINLINK_API_KEY"),
                "test"), clear=True):
            validate_reference("chainlink")

    def test_exclusive_lock_released(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"lock"
            with exclusive(p):
                with self.assertRaises(RuntimeError):
                    with exclusive(p):
                        pass
            with exclusive(p):
                pass
            self.assertEqual(settings(Path(folder)/"missing.sqlite"), {})
