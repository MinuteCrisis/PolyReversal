import unittest
from decimal import Decimal
from unittest.mock import patch

from polyreversal.collector import attach_minimums, tick_metadata
from polyreversal.order_grid import limit_order, quote_limit
from polyreversal.models import Book, Level
from polyreversal.stream import LocalBooks


class OrderGridTests(unittest.TestCase):
    def test_depth_partial_fill_and_per_level_fees(self):
        book = Book((Level(.20, 2), Level(.21, 3), Level(.23, 20)))
        quote = quote_limit(book, ".219", "6.129", ".01", 5, "BUY", ".05")
        self.assertEqual(quote["limit"], Decimal(".21"))
        self.assertEqual(quote["requested"], Decimal("6.12"))
        self.assertEqual(quote["filled"], 5)
        self.assertEqual(quote["remaining"], Decimal("1.12"))
        self.assertEqual(quote["notional"], Decimal("1.03"))
        self.assertEqual(quote["fee"], Decimal(".040885"))

    def test_sell_and_invalid_book_tick(self):
        book = Book((), (Level(.24, 3), Level(.23, 4)))
        quote = quote_limit(book, ".231", 5, ".01", 5, "SELL", ".01")
        self.assertEqual(quote["filled"], 3)
        with self.assertRaises(ValueError):
            quote_limit(Book((Level(.205, 10),)), ".21", 5, ".01", 5, "BUY", 0)

    def test_rounding_preserves_price_limit_and_budget(self):
        self.assertEqual(limit_order(".2349", "5.129", ".005", "5", "BUY"),
                         (Decimal(".230"), Decimal("5.12")))
        self.assertEqual(limit_order(".2349", "5.129", ".005", "5", "SELL"),
                         (Decimal(".235"), Decimal("5.12")))
        self.assertIsNone(limit_order(".2", "4.999", ".01", "5", "BUY"))
        self.assertIsNone(limit_order(".001", "5", ".01", "5", "BUY"))
        with self.assertRaises(ValueError):
            limit_order(".2", 5, 0, 5, "BUY")

    def test_tick_changes_are_recorded_without_assuming_a_default(self):
        books = LocalBooks()
        books.apply({"event_type": "book", "asset_id": "a", "bids": [],
                     "asks": [], "tick_size": ".01"})
        books.apply({"event_type": "tick_size_change", "asset_id": "a",
                     "new_tick_size": ".001"})
        self.assertEqual(tick_metadata(books.books["a"]["tick_size"], None),
                         {"tick_up": "0.001"})
        self.assertEqual(tick_metadata("NaN", "bad"), {})

    @patch("polyreversal.collector.request")
    def test_discovery_attaches_per_side_constraints(self, request):
        request.return_value = [
            {"asset_id": "a", "min_order_size": "5", "tick_size": ".01"},
            {"asset_id": "b", "min_order_size": "6", "tick_size": ".001"}]
        markets = attach_minimums([{"up_id": "a", "down_id": "b"}])
        self.assertEqual(markets[0]["tick_up"], "0.01")
        self.assertEqual(markets[0]["tick_down"], "0.001")
        self.assertEqual(markets[0]["min_down"], 6)
