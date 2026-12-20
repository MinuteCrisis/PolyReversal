import json
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .store import Store
from .simulator import Simulator, Config


def paper(path, config=Config(), interval=10):
    store = Store(path)
    try:
        saved = store.setting("paper_config")
        if saved is not None and "sizing_mode" not in saved:
            saved = asdict(Config(**{**saved, "sizing_mode": "fixed"}))
        if saved is not None and saved != asdict(config):
            raise ValueError("Paper configuration differs from the persisted run. Use a separate database for a new run.")
        if saved is None:
            store.set_setting("paper_config", asdict(config))
            store.set_setting("paper_started", time.time())
        started = store.setting("paper_started")
        while not store.setting("stop", False):
            rows, outcomes = store.load_all()
            rows = [s for s in rows if s.ts >= started]
            result = Simulator(config).run(rows, outcomes, as_of=time.time(),
                                           resolution_times=store.resolution_times())
            result["updated"] = time.time()
            result["mode"] = "PAPER"
            store.set_setting("paper_report", result)
            timelines = [(t["market"], t["timeline"]) for t in result["trade_details"]]
            timelines += [(p["market"], p["timeline"]) for p in result["open_positions"]]
            store.journal(timelines)
            time.sleep(interval)
    finally:
        store.close()


def serve(path, port=8765):
    Store(path).close()
    html = Path(__file__).with_name("status.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                return self.send(200, html, "text/html; charset=utf-8")
            if self.path != "/api/status":
                return self.send(404, b"{}", "application/json")
            store = Store(path)
            try:
                rows, outcomes = store.load_all()
                data = {"stop": store.setting("stop", False), "snapshots": len(rows),
                        "resolved": len(outcomes), "paper": store.setting("paper_report")}
                self.send(200, json.dumps(data).encode(), "application/json")
            finally:
                store.close()

        def do_POST(self):
            # Require a custom header, which cross-origin forms cannot supply.
            if self.path != "/api/stop" or self.headers.get("X-PolyReversal") != "local":
                return self.send(403, b"{}", "application/json")
            store = Store(path)
            try:
                store.set_setting("stop", True)
                self.send(200, b'{"stop":true}', "application/json")
            finally:
                store.close()

    print(f"Local status: http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
