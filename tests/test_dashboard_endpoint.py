import http.client
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from polyreversal.local import serve
from polyreversal.store import Store


class DashboardEndpointTests(unittest.TestCase):
    def test_local_stop_requires_trusted_origin_and_header(self):
        ready = threading.Event()
        servers = []

        class TestServer(ThreadingHTTPServer):
            def __init__(self, address, handler):
                super().__init__((address[0], 0), handler)
                servers.append(self)
                ready.set()

            def serve_forever(self):
                try:
                    super().serve_forever(poll_interval=.05)
                finally:
                    self.server_close()

        with tempfile.TemporaryDirectory() as directory, patch(
                "polyreversal.local.ThreadingHTTPServer", TestServer):
            path = str(Path(directory)/"test.sqlite")
            thread = threading.Thread(target=serve, args=(path, 8765), daemon=True)
            thread.start()
            self.assertTrue(ready.wait(5))
            server = servers[0]
            port = server.server_port

            def request(method, route, headers):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    connection.request(method, route, headers=headers)
                    response = connection.getresponse()
                    response.read()
                    return response.status
                finally:
                    connection.close()

            try:
                self.assertEqual(request("GET", "/", {}), 200)
                self.assertEqual(request("GET", "/", {"Host": "evil.example"}), 403)
                self.assertEqual(request("POST", "/api/stop",
                    {"X-PolyReversal": "local", "Origin": "http://evil.example"}), 403)
                self.assertEqual(request("POST", "/api/stop", {}), 403)
                self.assertEqual(request("POST", "/api/stop",
                    {"X-PolyReversal": "local", "Origin": f"http://127.0.0.1:{port}"}), 200)
                store = Store(path)
                try:
                    self.assertTrue(store.setting("stop"))
                finally:
                    store.close()
            finally:
                server.shutdown()
                thread.join(5)
