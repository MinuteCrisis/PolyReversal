import io
import json
import unittest
from unittest.mock import patch

from polyreversal.forward_data_audit import cross_check_settlements, gamma_outcome


class ForwardDataAuditTests(unittest.TestCase):
    def test_resolved_outcome_matches_label_and_market(self):
        meta = {"slug": "fixture", "market": "0xab", "up_id": "11", "down_id": "12"}
        response = {"conditionId": "0xAB", "closed": True,
                    "outcomes": '["Down", "Up"]', "outcomePrices": '["0", "1"]',
                    "clobTokenIds": '["12", "11"]'}
        with patch("polyreversal.forward_data_audit.urlopen",
                   return_value=io.BytesIO(json.dumps(response).encode())):
            self.assertEqual(gamma_outcome(meta)["outcome"], "UP")
        response["clobTokenIds"] = '["11", "12"]'
        with patch("polyreversal.forward_data_audit.urlopen",
                   return_value=io.BytesIO(json.dumps(response).encode())):
            self.assertEqual(gamma_outcome(meta)["status"], "token_mapping_mismatch")
        response["conditionId"] = "0xAC"
        with patch("polyreversal.forward_data_audit.urlopen",
                   return_value=io.BytesIO(json.dumps(response).encode())):
            self.assertEqual(gamma_outcome(meta)["status"], "market_id_mismatch")

    def test_authoritative_outcome_conflict_is_not_a_pass(self):
        records = cross_check_settlements(
            {"m": ({"slug": "fixture"}, "DOWN", {"independent_signal"})},
            fetch=lambda _: {"status": "verified", "outcome": "UP"},
        )
        self.assertEqual(records[0]["status"], "outcome_mismatch")
