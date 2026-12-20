import json
import sqlite3
import time
from pathlib import Path
from .models import Snapshot


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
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
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reference_prices VALUES (?,?,?,?)", (coin, source, ts, price))

    def reference(self, coin, ts, start):
        # Select a single source with observations available at decision time.
        for source in ("chainlink_twap", "binance_spot"):
            current = self.db.execute("SELECT ts,price FROM reference_prices WHERE coin=? AND source=? AND ts<=? ORDER BY ts DESC LIMIT 1",
                                      (coin, source, ts)).fetchone()
            opening = self.db.execute("SELECT ts,price FROM reference_prices WHERE coin=? AND source=? AND ts<=? ORDER BY ts DESC LIMIT 1",
                                      (coin, source, start)).fetchone()
            candle = self.db.execute("SELECT price FROM reference_openings WHERE coin=? AND source=? AND start=? AND observed<=?",
                                     (coin, source, start, ts)).fetchone()
            if current and ts-current[0] <= 5 and candle:
                return {"underlying": current[1], "opening": candle[0], "reference_source": source}
            if current and opening and ts-current[0] <= 5 and start-opening[0] <= 5:
                return {"underlying": current[1], "opening": opening[1], "reference_source": source}
        return {}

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
