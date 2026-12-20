import json
import socket
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from polyreversal.paperclip_sync import sync


@contextmanager
def fake_server(uncertain=False):
    state = {"issues": [], "posts": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps(state["issues"]).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            state["posts"] += 1
            item = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            item["id"] = str(state["posts"])
            state["issues"].append(item)
            if uncertain and state["posts"] == 1:
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            self.send_response(201)
            self.end_headers()
            self.wfile.write(json.dumps(item).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:"+str(server.server_port), state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class PaperclipHttpTests(unittest.TestCase):
    def setUp(self):
        self.tasks = [{"title": "Research", "description": "<!-- marker-a -->",
                       "marker": "marker-a"}]

    def test_deduplicates_existing_issue(self):
        with fake_server() as (base, state):
            first = sync(base, "company", self.tasks, publish=True)
            second = sync(base, "company", self.tasks, publish=True)
            self.assertEqual(first["results"][0]["status"], "created")
            self.assertEqual(second["results"][0]["status"], "already_exists")
            self.assertEqual(state["posts"], 1)
            self.assertNotIn("marker", state["issues"][0])

    def test_uncertain_post_is_not_retried(self):
        with fake_server(uncertain=True) as (base, state):
            with self.assertRaises(OSError):
                sync(base, "company", self.tasks, publish=True)
            self.assertEqual(state["posts"], 1)
            result = sync(base, "company", self.tasks, publish=True)
            self.assertEqual(result["results"][0]["status"], "already_exists")
            self.assertEqual(state["posts"], 1)
