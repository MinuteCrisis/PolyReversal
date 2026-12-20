import unittest

from polyreversal.twap_entry_study import compare


class TwapEntryStudyTests(unittest.TestCase):
    def test_unfilled_signals_remain_in_denominator(self):
        rows = [{'market': str(i), 'ts': i*10, 'available': i*10+1,
                 'probability': .5, 'pnl': pnl, 'filled': filled}
                for i, (pnl, filled) in enumerate(((1, True), (0, False), (2, True)))]
        r = compare(rows, prior=1)
        self.assertEqual((r['eligible'], r['filled'], r['unfilled']), (2, 1, 1))
        self.assertEqual(r['take_all_pnl'], 2)

    def test_unavailable_labels_do_not_train(self):
        rows = [{'market': 'a', 'ts': 0, 'available': 100, 'probability': .5, 'pnl': 5},
                {'market': 'b', 'ts': 10, 'available': 110, 'probability': .5, 'pnl': -5}]
        self.assertEqual(compare(rows, prior=1)['eligible'], 0)

    def test_invalid_probability_rejected(self):
        for p in (float('nan'), 1.2, -1):
            with self.assertRaises(ValueError):
                compare([{'market': 'a', 'ts': 0, 'available': 1, 'probability': p, 'pnl': 1}])
