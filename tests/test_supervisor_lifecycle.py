import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal.supervisor import _supervise


class Child:
    def __init__(self, code=None):
        self.code = code
        self.terminated = False
        self.waited = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 0

    def wait(self, timeout=None):
        self.waited = True
        return self.code


class SupervisorLifecycleTests(unittest.TestCase):
    def test_failed_child_restarts_and_shutdown_requests_owned_services(self):
        clock = [0]
        created = []
        stops = []

        def sleep(seconds):
            clock[0] += seconds
            if clock[0] == 2:
                created[0][1].code = 1

        def popen(cmd, **kwargs):
            child = Child()
            created.append((cmd[0], child))
            return child

        with tempfile.TemporaryDirectory() as folder, \
             patch("polyreversal.supervisor.settings", return_value={}), \
             patch("polyreversal.supervisor.commands", return_value={
                 "collector": ["collector"], "bot": ["bot"], "dashboard": ["dashboard"]}), \
             patch("polyreversal.supervisor.time.monotonic", side_effect=lambda: clock[0]), \
             patch("polyreversal.supervisor.time.sleep", side_effect=sleep), \
             patch("polyreversal.supervisor.subprocess.Popen", side_effect=popen), \
             patch("polyreversal.supervisor.subprocess.run", side_effect=lambda cmd, **kw: stops.append(cmd)):
            _supervise(Path(folder)/"test.sqlite", 8765, None, Path(folder), "none", 8, None)
        self.assertEqual([n for n,c in created].count("collector"), 2)
        self.assertEqual(len(stops), 2)
        self.assertTrue(next(c for n,c in created if n == "dashboard").terminated)
        self.assertTrue(all(c.waited for n,c in created if c.code is None))

    def test_normal_child_exit_shuts_down_without_restart(self):
        clock = [0]
        created = []

        def sleep(seconds):
            clock[0] += seconds
            created[0].code = 0

        def popen(cmd, **kwargs):
            child = Child()
            created.append(child)
            return child

        with tempfile.TemporaryDirectory() as folder, \
             patch("polyreversal.supervisor.settings", return_value={}), \
             patch("polyreversal.supervisor.commands", return_value={
                 "collector": ["collector"], "bot": ["bot"]}), \
             patch("polyreversal.supervisor.time.monotonic", side_effect=lambda: clock[0]), \
             patch("polyreversal.supervisor.time.sleep", side_effect=sleep), \
             patch("polyreversal.supervisor.subprocess.Popen", side_effect=popen), \
             patch("polyreversal.supervisor.subprocess.run"):
            _supervise(Path(folder)/"test.sqlite", 8765, None, Path(folder), "none", 20, None)
        self.assertEqual(len(created), 2)
        self.assertTrue(created[1].waited)
