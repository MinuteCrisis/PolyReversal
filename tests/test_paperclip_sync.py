import io
import json
import unittest
from unittest.mock import patch

from polyreversal.coordination_packet import packet
from polyreversal.paperclip_sync import endpoint, proposals, sync


class PaperclipSyncTests(unittest.TestCase):
    def test_loopback_only_and_dry_run(self):
        for base in ("https://example.com", "http://example.com", "http://user@localhost",
                     "http://127.0.0.1/other"):
            with self.assertRaises(ValueError):
                endpoint(base, "company")
        with patch("urllib.request.build_opener") as network:
            result = sync("http://127.0.0.1:3100", "company", proposals(packet()))
            self.assertEqual(result["mode"], "dry_run")
            network.assert_not_called()

    def test_localhost_is_pinned_and_invalid_ports_rejected(self):
        self.assertEqual(endpoint("http://localhost:3100", "company"),
                         "http://127.0.0.1:3100/api/companies/company/issues")
        self.assertEqual(endpoint("http://[::1]:3100", "company"),
                         "http://[::1]:3100/api/companies/company/issues")
        with self.assertRaises(ValueError):
            endpoint("http://localhost:99999", "company")

    def test_publish_skips_existing_and_uses_backlog(self):
        tasks = proposals(packet(), "agent-1")
        requests = []
        class Opener:
            def open(self, req, timeout):
                requests.append(req)
                if req.method == "GET":
                    return io.BytesIO(json.dumps([{"description": tasks[0]["description"]}]).encode())
                return io.BytesIO(b'{"id":"new"}')
        with patch("urllib.request.build_opener", return_value=Opener()):
            result = sync("http://127.0.0.1:3100", "company", tasks, publish=True, token="test")
        self.assertEqual(result["results"][0]["status"], "already_exists")
        self.assertEqual(len(requests), 4)
        posted = [json.loads(r.data) for r in requests[1:]]
        self.assertEqual(posted[0]["status"], "backlog")
        self.assertEqual(posted[-1]["assigneeAgentId"], "agent-1")
        self.assertNotIn("marker", posted[-1])

    def test_untrusted_packet_text_is_ignored(self):
        review = packet()
        review["tasks"][0]["title"] = "secret"
        review["evidence"] = {"calibration": {"markets": 3, "secret": "token"}}
        result = json.dumps(proposals(review))
        self.assertNotIn("secret", result)
        self.assertNotIn("token", result)
