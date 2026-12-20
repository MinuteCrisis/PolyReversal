import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal import prearmed_budget_forward, prearmed_budget_shadow
from polyreversal.prearmed_budget_simulator import PrearmedBudgetSimulator
from polyreversal.shadow_forward import CANDIDATES


class PrearmedBudgetWrapperTests(unittest.TestCase):
    def test_registration(self):
        self.assertEqual(CANDIDATES["prearmed_budget"],
                         (PrearmedBudgetSimulator, "prearmed_budget_simulator.py"))

    def test_publish_uses_separate_candidate_and_atomic_report(self):
        with tempfile.TemporaryDirectory() as directory, patch(
                "polyreversal.prearmed_budget_shadow.update",
                return_value={"models": {"prearmed_budget": {"net_profit": 1}}}) as update:
            output = Path(directory)/"report.json"
            result = prearmed_budget_shadow.publish("source", "state", output)
            update.assert_called_once_with("source", "state", candidate_factory=PrearmedBudgetSimulator,
                candidate_file="prearmed_budget_simulator.py", candidate_name="prearmed_budget")
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), result)
            self.assertFalse(output.with_suffix(".json.tmp").exists())
