import json
import sqlite3
import time
from pathlib import Path
from .models import Snapshot


class Store:
    def __init__(self, path, readonly=False):
        if readonly:
            self.db = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=5)
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Multiple paper workers share the WAL database. Wait for short writers
        # instead of interrupting a portfolio on transient contention.
        self.db = sqlite3.connect(path, timeout=30)
        self.db.execute("PRAGMA busy_timeout=30000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS markets (id TEXT PRIMARY KEY, payload TEXT NOT NULL, outcome TEXT);
        CREATE TABLE IF NOT EXISTS snapshots (market TEXT NOT NULL, ts REAL NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(market, ts));
        CREATE TABLE IF NOT EXISTS transitions (id INTEGER PRIMARY KEY, position TEXT NOT NULL,
            ts REAL NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reference_prices (coin TEXT NOT NULL, source TEXT NOT NULL,
            ts REAL NOT NULL, price REAL NOT NULL, PRIMARY KEY(coin,source,ts));
        CREATE TABLE IF NOT EXISTS reference_receipts (coin TEXT NOT NULL, source TEXT NOT NULL,
            ts REAL NOT NULL, received REAL NOT NULL, PRIMARY KEY(coin,source,ts));
        CREATE TABLE IF NOT EXISTS reference_openings (coin TEXT NOT NULL, source TEXT NOT NULL,
            start REAL NOT NULL, observed REAL NOT NULL, price REAL NOT NULL, PRIMARY KEY(coin,source,start));
        """)
        if "resolved_at" not in {r[1] for r in self.db.execute("PRAGMA table_info(markets)")}:
            self.db.execute("ALTER TABLE markets ADD COLUMN resolved_at REAL")
            self.db.commit()

    def market(self, m):
        with self.db:
            self.db.execute("""INSERT INTO markets(id,payload) VALUES (?,?)
                ON CONFLICT(id) DO UPDATE SET payload=excluded.payload""", (m["market"], json.dumps(m)))
        opening = m.get("reference_opening")
        if opening:
            self.reference_opening(m["coin"], opening["source"], m["start"],
                                   opening["observed"], opening["price"])

    def snapshot(self, row):
        if "underlying" not in row:
            reference = self.reference(row["coin"], row["ts"], row["start"])
            if reference:
                row = {**row, **reference}
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)",
                            (row["market"], row["ts"], json.dumps(row)))

    def outcome(self, market, outcome):
        if outcome not in ("UP", "DOWN"):
            raise ValueError("Invalid outcome")
        with self.db:
            self.db.execute("UPDATE markets SET outcome=?,resolved_at=? WHERE id=? AND outcome IS NULL",
                            (outcome, time.time(), market))

    def reference_price(self, coin, source, ts, price):
        from math import isfinite
        if not isfinite(ts) or not isfinite(price) or price <= 0:
            raise ValueError("Invalid reference price")
        received = time.time()
        with self.db:
            inserted = self.db.execute("INSERT OR IGNORE INTO reference_prices VALUES (?,?,?,?)",
                                       (coin, source, ts, price)).rowcount
            if inserted:
                self.db.execute("INSERT OR IGNORE INTO reference_receipts VALUES (?,?,?,?)",
                                (coin, source, ts, received))

    def reference(self, coin, ts, start):
        # Select a single source with observations available at decision time.
        for source in ("chainlink_twap", "binance_spot"):
            query = """SELECT p.ts,p.price FROM reference_prices p LEFT JOIN reference_receipts r
                ON r.coin=p.coin AND r.source=p.source AND r.ts=p.ts
                WHERE p.coin=? AND p.source=? AND p.ts<=? AND COALESCE(r.received,p.ts)<=?
                ORDER BY p.ts DESC LIMIT 1"""
            current = self.db.execute(query, (coin, source, ts, ts)).fetchone()
            opening = self.db.execute(query, (coin, source, start, ts)).fetchone()
            candle = self.db.execute("SELECT price FROM reference_openings WHERE coin=? AND source=? AND start=? AND observed<=?",
                                     (coin, source, start, ts)).fetchone()
            if current and ts-current[0] <= 5 and candle:
                return {"underlying": current[1], "opening": candle[0], "reference_source": source}
            if current and opening and ts-current[0] <= 5 and start-opening[0] <= 5:
                return {"underlying": current[1], "opening": opening[1], "reference_source": source}
        return {}

    def reference_batch(self, source, points, received):
        """Store snapshot history with its actual arrival time in one transaction."""
        from math import isfinite
        if not isfinite(received):
            raise ValueError("Invalid receipt time")
        with self.db:
            for coin, ts, price in points:
                if not all(isfinite(v) for v in (ts, price)) or ts > received or price <= 0:
                    raise ValueError("Invalid reference point")
                inserted = self.db.execute("INSERT OR IGNORE INTO reference_prices VALUES (?,?,?,?)",
                                           (coin, source, ts, price)).rowcount
                if inserted:
                    self.db.execute("INSERT OR IGNORE INTO reference_receipts VALUES (?,?,?,?)",
                                    (coin, source, ts, received))

    def reference_opening(self, coin, source, start, observed, price):
        from math import isfinite
        if not all(isfinite(x) for x in (start, observed, price)) or observed < start or price <= 0:
            raise ValueError("Invalid reference opening")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reference_openings VALUES (?,?,?,?,?)",
                            (coin, source, start, observed, price))

    def unresolved(self):
        return [json.loads(x[0]) for x in self.db.execute("SELECT payload FROM markets WHERE outcome IS NULL")
                if json.loads(x[0])["end"] <= time.time()]

    def current_markets(self, now):
        rows = self.db.execute("""SELECT payload FROM markets
            WHERE json_extract(payload,'$.start') <= ? AND json_extract(payload,'$.end') > ?
            AND outcome IS NULL""", (now, now))
        return [json.loads(r[0]) for r in rows]

    def transition(self, position, ts, state, payload):
        with self.db:
            self.db.execute("INSERT INTO transitions(position,ts,state,payload) VALUES (?,?,?,?)",
                            (position, ts, state, json.dumps(payload)))

    def load(self):
        outcomes = dict(self.db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in self.db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market") if json.loads(p)["market"] in outcomes]
        return rows, outcomes

    def load_all(self):
        outcomes = dict(self.db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in self.db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
        return rows, outcomes

    def load_window(self, after, through):
        rows = [Snapshot.parse(json.loads(p)) for (p,) in self.db.execute(
            "SELECT payload FROM snapshots WHERE ts > ? AND ts <= ? ORDER BY ts,market", (after, through))]
        outcomes = dict(self.db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        return rows, outcomes

    def iter_resolved_markets(self):
        markets = self.db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL").fetchall()
        for market, outcome in markets:
            rows = [Snapshot.parse(json.loads(p)) for (p,) in self.db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if rows:
                yield rows, {market: outcome}

    def ensure_time_index(self):
        self.db.execute("CREATE INDEX IF NOT EXISTS snapshots_time ON snapshots(ts)")
        self.db.commit()

    def resolution_times(self):
        return dict(self.db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))

    def setting(self, key, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def journal(self, timelines):
        with self.db:
            self.db.execute("DELETE FROM transitions WHERE position LIKE 'paper:%'")
            for market, timeline in timelines:
                for t in timeline:
                    self.db.execute("INSERT INTO transitions(position,ts,state,payload) VALUES (?,?,?,?)",
                                    ("paper:"+market, t["ts"], t["state"], "{}"))

    def close(self):
        self.db.close()
