import unittest
from polyreversal.fill_persistence_audit import retained
from polyreversal.models import Book, Level, Snapshot


class FillPersistenceTests(unittest.TestCase):
    def test_depth_and_price_must_persist(self):
        book = Book((Level(.2, 5),))
        snap = Snapshot("m", "BTC", 1, 0, 900, book, book, .01)
        fill = {"side": "UP", "levels": [[.2, 3], [.2, 2]]}
        self.assertTrue(retained(fill, snap))
        fill["levels"].append([.2, 1])
        self.assertFalse(retained(fill, snap))
        fill["levels"] = [[.21, 1]]
        self.assertFalse(retained(fill, snap))
