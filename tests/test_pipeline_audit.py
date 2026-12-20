import unittest

from polyreversal.pipeline_audit import hedge_stage, result, signal_stage


class PipelineAuditTests(unittest.TestCase):
    def test_empty_evidence_is_insufficient(self):
        self.assertEqual(result(0, [])['status'], 'insufficient')
        self.assertEqual(hedge_stage([], [])['status'], 'insufficient')

    def test_timeline_order_violation(self):
        trade = {'market': 'm', 'timeline': [{'ts': 2}, {'ts': 1}], 'fills': []}
        audit = signal_stage([trade], [])
        self.assertEqual(audit['status'], 'failed')
        self.assertEqual(audit['errors'][0]['issue'], 'out_of_order_timeline')

    def test_hedge_overfill_and_same_side(self):
        trade = {'market': 'm', 'side': 'UP', 'pnl': -1, 'fills': [
            {'leg': 'entry', 'quantity': 5, 'side': 'UP'},
            {'leg': 'hedge', 'quantity': 6, 'side': 'UP'}]}
        audit = hedge_stage([trade], [])
        self.assertEqual(audit['status'], 'failed')
        self.assertEqual(len(audit['errors']), 2)

    def test_missing_legacy_fills_are_not_passed(self):
        self.assertEqual(hedge_stage([{'market': 'm'}], [])['status'], 'insufficient')
