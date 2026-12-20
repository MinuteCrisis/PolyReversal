import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal.supervisor import _supervise, heartbeat_expired, shadow_expired


class Child:
    def __init__(self):
        self.code = None
        self.terminated = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 1

    def wait(self, timeout=None):
        return self.code


class WatchdogTests(unittest.TestCase):
    def test_shadow_watermark_freshness(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"report.json"
            self.assertTrue(shadow_expired(path, 100))
            path.write_text('{"watermark": 90}', encoding="utf-8")
            self.assertFalse(shadow_expired(path, 100))
            self.assertTrue(shadow_expired(path, 400))
            self.assertTrue(shadow_expired(path, 80))

    def test_heartbeat_and_stop_flags(self):
        self.assertTrue(heartbeat_expired("bot", {"bot_heartbeat": 10}, 200))
        self.assertFalse(heartbeat_expired("bot", {"bot_heartbeat": 190}, 200))
        self.assertFalse(heartbeat_expired("bot", {"stop": True}, 200))
        self.assertFalse(heartbeat_expired("collector", {}, 200))
        self.assertTrue(heartbeat_expired("collector", {"bot_status": "running"}, 200))

    def test_stalled_shadow_is_restarted_and_stopped(self):
        clock, children = [0], []

        def sleep(seconds):
            clock[0] += seconds

        def spawn(*args, **kwargs):
            child = Child()
            children.append(child)
            return child

        with tempfile.TemporaryDirectory() as folder, \
             patch("polyreversal.supervisor.settings", return_value={}), \
             patch("polyreversal.supervisor.commands", return_value={"prearmed_hedge_shadow": ["shadow"]}), \
             patch("polyreversal.supervisor.shadow_expired", return_value=True), \
             patch("polyreversal.supervisor.STARTUP_GRACE", 2), \
             patch("polyreversal.supervisor.WATCH_INTERVAL", 2), \
             patch("polyreversal.supervisor.subprocess.Popen", side_effect=spawn), \
             patch("polyreversal.supervisor.time.monotonic", side_effect=lambda: clock[0]), \
             patch("polyreversal.supervisor.time.sleep", side_effect=sleep):
            _supervise(Path(folder)/"test.sqlite", 8765, None, Path(folder), "none", 12, None)
        self.assertGreaterEqual(len(children), 2)
        self.assertTrue(children[0].terminated)
        self.assertTrue(children[-1].terminated)

    def test_owned_hung_child_restarts_after_two_checks(self):
        clock, children = [0], []

        def sleep(seconds):
            clock[0] += seconds

        def spawn(*args, **kwargs):
            child = Child()
            children.append(child)
            return child

        with tempfile.TemporaryDirectory() as folder, \
             patch("polyreversal.supervisor.settings", return_value={"bot_heartbeat": 1}), \
             patch("polyreversal.supervisor.commands", return_value={"bot": ["bot"]}), \
             patch("polyreversal.supervisor.STARTUP_GRACE", 2), \
             patch("polyreversal.supervisor.WATCH_INTERVAL", 2), \
             patch("polyreversal.supervisor.HEARTBEAT_TIMEOUT", 3), \
             patch("polyreversal.supervisor.time.monotonic", side_effect=lambda: clock[0]), \
             patch("polyreversal.supervisor.time.time", side_effect=lambda: clock[0]+100), \
             patch("polyreversal.supervisor.time.sleep", side_effect=sleep), \
             patch("polyreversal.supervisor.subprocess.Popen", side_effect=spawn), \
             patch("polyreversal.supervisor.subprocess.run"):
            _supervise(Path(folder)/"test.sqlite", 8765, None, Path(folder), "none", 9, None)
        self.assertGreaterEqual(len(children), 2)
        self.assertTrue(children[0].terminated)
