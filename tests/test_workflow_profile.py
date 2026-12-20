import subprocess
import unittest
from unittest.mock import patch

from polyreversal.workflow_profile import measure


class WorkflowProfileTests(unittest.TestCase):
    def test_timeout_is_reported(self):
        with patch("polyreversal.workflow_profile.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("test", 1)):
            self.assertEqual(measure("readiness", 1)["status"], "timed_out")

    def test_only_allowlisted_read_only_tasks(self):
        with self.assertRaises(ValueError):
            measure("stop")
        with self.assertRaises(ValueError):
            measure("readiness", 121)
