import unittest
from polyreversal.local import trusted_request


class DashboardSecurityTests(unittest.TestCase):
    def test_loopback_and_same_origin(self):
        self.assertTrue(trusted_request("127.0.0.1:8766", None, 8766))
        self.assertTrue(trusted_request("localhost:8766", "http://localhost:8766", 8766))
        self.assertTrue(trusted_request("localhost", "http://localhost", 80))

    def test_rebinding_and_cross_origin_rejected(self):
        for host, origin in [(None, None), ("evil.example:8766", None),
                             ("localhost.evil.example:8766", None),
                             ("localhost:8766", "https://evil.example"),
                             ("localhost:8766", "http://localhost:8765"),
                             ("localhost:8765", None)]:
            self.assertFalse(trusted_request(host, origin, 8766))
