import unittest
from types import SimpleNamespace
from polyreversal.experimental_prearmed_risk import ExperimentalPrearmedRisk, LossSizedPrearmedRisk


class LossSizingTests(unittest.TestCase):
    def test_loss_cap_is_based_on_entry_cost(self):
        risk = SimpleNamespace(exposure=4.8)
        gross = ExperimentalPrearmedRisk().quantity_cap(risk, .2, .05, .97)
        loss = LossSizedPrearmedRisk().quantity_cap(risk, .2, .05, .97)
        self.assertLess(gross, 5)
        self.assertGreater(loss, 5)
        self.assertAlmostEqual(loss*(.2+.05*.2*.8), 4.8)


if __name__ == "__main__":
    unittest.main()
