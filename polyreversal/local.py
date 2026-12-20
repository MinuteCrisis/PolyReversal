import json
import time
from collections import defaultdict
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .store import Store
from .simulator import Simulator, Config


def trusted_request(host, origin, port):
    """Reject non-loopback authorities and cross-origin browser requests."""
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed.update({"127.0.0.1", "localhost"})
    if not host or host.lower() not in allowed:
        return False
    return not origin or origin.lower() == "http://" + host.lower()


def scanner(store, now):
    from .features import score
    from .models import Snapshot
    histories = defaultdict(list)
    for (payload,) in store.db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts", (now-90, now)):
        s = Snapshot.parse(json.loads(payload))
        if s.end > now:
            histories[s.market].append(s)
    result = []
    for h in histories.values():
        s = h[-1]
        if now-s.ts > 15:
            continue
        asks = {side: s.book(side).asks[0].price if s.book(side).asks else None
                for side in ("UP", "DOWN")}
        available = [(p, side) for side,p in asks.items() if p is not None]
        if not available:
            continue
        _, side = min(available)
        value, parts = score(h, side)
        result.append({"coin": s.coin, "market": s.market, "asks": asks, "side": side,
                       "score": value, "factors": parts, "remaining": s.end-now,
                       "reference_source": s.reference_source,
                       "status": "candidate" if min(available)[0] <= .2 else "monitoring"})
    return sorted(result, key=lambda r: r["score"], reverse=True)


def paper(path, config=Config(), interval=10):
    store = Store(path)
    try:
        saved = store.setting("paper_config")
        if saved is not None:
            saved = asdict(Config(**{"sizing_mode": "fixed", **saved}))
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
    initial = Store(path)
    initial.ensure_time_index()
    initial.close()
    html = Path(__file__).with_name("status.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def trusted(self):
            return trusted_request(self.headers.get("Host"), self.headers.get("Origin"),
                                   self.server.server_port)

        def send(self, status, data, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.trusted():
                return self.send(403, b"{}", "application/json")
            if self.path == "/":
                return self.send(200, html, "text/html; charset=utf-8")
            if self.path != "/api/status":
                return self.send(404, b"{}", "application/json")
            store = Store(path)
            try:
                report = store.setting("bot_report", {})
                baseline = report.get("models", {}).get("baseline", {})
                failures = [t for t in baseline.get("trade_details", []) if not t.get("completed_pair")]
                data = {"strategy_configs": store.setting("bot_settings", {}).get("variants", {}),
                        "paper_shadows": shadow_reports(path),
                        "failed_reversals": {"count": len(failures),
                            "pnl": sum(t.get("pnl", 0) for t in failures),
                            "recent": failures[-20:]},
                        "stop": store.setting("stop", False),
                        "snapshots": store.db.execute("SELECT count(*) FROM snapshots").fetchone()[0],
                        "resolved": store.db.execute("SELECT count(*) FROM markets WHERE outcome IS NOT NULL").fetchone()[0],
                        "paper": store.setting("paper_report"), "bot_status": store.setting("bot_status"),
                        "feed_age": store.setting("bot_feed_age"), "scanner": scanner(store, time.time()),
                        "models": {k: {f:v[f] for f in ("starting", "ending", "net_profit", "trades",
                            "hedge_completion_rate", "max_drawdown_settled")}
                            for k,v in store.setting("bot_report", {}).get("models", {}).items()}}
                self.send(200, json.dumps(data).encode(), "application/json")
            finally:
                store.close()

        def do_POST(self):
            # Require a custom header, which cross-origin forms cannot supply.
            if (not self.trusted() or self.path != "/api/stop"
                    or self.headers.get("X-PolyReversal") != "local"):
                return self.send(403, b"{}", "application/json")
            store = Store(path)
            try:
                store.set_setting("stop", True)
                self.send(200, b'{"stop":true}', "application/json")
            finally:
                store.close()

    print(f"Local status: http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def shadow_reports(db_path):
    from .dashboard_shadows import read
    return read(Path(db_path).resolve().parent.parent / "reports", time.time())
