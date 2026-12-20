import unittest
from polyreversal.reference_alignment import classify


class AlignmentTests(unittest.TestCase):
    def test_contract_and_source_must_match(self):
        rules = "Chainlink 60-second TWAP https://data.chain.link/streams/btc-usd-twap-60s-streams"
        self.assertEqual(classify("BTC", rules, "chainlink_twap"), "source_aligned")
        self.assertEqual(classify("BTC", rules, "binance_spot"), "proxy_or_missing")
        self.assertEqual(classify("ETH", rules, "chainlink_twap"), "unknown_contract_reference")
        self.assertEqual(classify("BTC", None, None), "unknown_contract_reference")
