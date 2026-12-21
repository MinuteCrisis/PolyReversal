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
    from .models import fee
    from .sizing import limits
    config_data = store.setting("bot_settings", {}).get("variants", {}).get("baseline", {})
    config = Config(**config_data)
    baseline = store.setting("bot_report", {}).get("models", {}).get("baseline", {})
    equity = baseline.get("ending", config.balance)
    risk = limits(config, max(0, equity), max(0, equity))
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
        price = asks[side]
        reason = None
        if price > config.entry:
            reason = "Entry price above configured threshold"
        elif s.end-now < config.min_remaining:
            reason = "Insufficient time remaining"
        elif min(risk.initial/(price+fee(1, price, s.fee_rate)),
                 risk.exposure/(config.pair_target+s.fee_rate/2)) < max(s.min_up, s.min_down):
            reason = "Estimated size below market minimum"
        result.append({"coin": s.coin, "market": s.market, "asks": asks, "side": side,
                       "score": value, "factors": parts, "remaining": s.end-now,
                       "reference_source": s.reference_source,
                       "screening_reason": reason,
                       "status": "candidate" if reason is None else "monitoring"})
    return sorted(result, key=lambda r: r["score"], reverse=True)


def dashboard_health(store, now, baseline):
    from .models import Snapshot, fill_fee
    latest = store.db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
    active = store.db.execute("""SELECT count(*) FROM markets WHERE outcome IS NULL
        AND json_extract(payload,'$.start') <= ? AND json_extract(payload,'$.end') > ?""",
        (now, now)).fetchone()[0]
    positions = baseline.get("open_positions", [])
    cash = baseline.get("cash")
    reserved = sum(p.get("reserved", 0) for p in positions)
    limits = baseline.get("current_limits", {})
    reserve_floor = limits.get("reserve", 0)
    heartbeat = store.setting("bot_heartbeat")
    collector = store.setting("predictor_heartbeat")
    marked = 0.0
    mark_complete = True
    for position in positions:
        if not position.get("original_qty"):
            continue
        row = store.db.execute("SELECT payload FROM snapshots WHERE market=? AND ts<=? ORDER BY ts DESC LIMIT 1",
                               (position["market"], now)).fetchone()
        if not row:
            mark_complete = False
            continue
        book = Snapshot.parse(json.loads(row[0]))
        qty, hedged = position["qty"], position["hedged"]
        if now-book.ts > 15 or position["original_qty"] <= 0:
            mark_complete = False
            continue
        remaining = max(0, qty-hedged)
        levels = []
        for level in book.book(position["side"]).bids:
            take = min(remaining, level.size)
            if take > 0:
                levels.append((level.price, take))
                remaining -= take
        if remaining > 1e-8:
            mark_complete = False
            continue
        value = hedged + sum(p*q for p,q in levels) - fill_fee(levels, book.fee_rate)
        cost = position["cost"]*qty/position["original_qty"] + position["hedge_cost"]
        marked += value-cost
    return {"latest_snapshot": latest, "active_markets": active,
            "database": "readable", "bot_heartbeat_age": now-heartbeat if heartbeat else None,
            "collector_heartbeat_age": now-collector if collector else None,
            "cash": cash, "reserved": reserved, "cash_floor": reserve_floor,
            "available_after_reserves": max(0, cash-reserved-reserve_floor) if cash is not None else None,
            "realized_pnl": sum(t.get("pnl", 0) for t in baseline.get("trade_details", [])),
            "unrealized_pnl": marked if mark_complete else None,
            "unrealized_note": "Estimated bid-depth liquidation less fees; unavailable for stale or insufficient books."}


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
            store = Store(path, readonly=True)
            try:
                report = store.setting("bot_report", {})
                baseline = report.get("models", {}).get("baseline", {})
                failures = [t for t in baseline.get("trade_details", []) if not t.get("completed_pair")]
                data = {"strategy_configs": store.setting("bot_settings", {}).get("variants", {}),
                        "health": dashboard_health(store, time.time(), baseline),
                        "paper_shadows": shadow_reports(path),
                        "feasibility": feasibility_report(path),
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


def feasibility_report(db_path):
    path = Path(db_path).resolve().parent.parent / "reports" / "feasibility-status.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["age_seconds"] = time.time()-data["watermark"]
        return data
    except (OSError, ValueError, KeyError):
        return {"status": "unavailable"}
