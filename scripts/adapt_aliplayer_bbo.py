"""Adapt verified Aliplayer BBO quotes to the paper replay schema, without inventing depth."""
import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from polyreversal.store import Store


def convert(source, destination, fee_rate, max_age=2):
    if not 0 <= fee_rate <= 1 or max_age <= 0:
        raise ValueError("Invalid assumed fee or quote age")
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    counts = Counter()
    src = sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)
    store = Store(destination)
    try:
        store.set_setting("aliplayer_bbo_provenance", {
            "source": str(Path(source).resolve()), "assumed_fee_rate": fee_rate,
            "max_other_quote_age_seconds": max_age, "depth": "displayed BBO only",
            "clock": "local receipt", "resolution_delay_seconds": 86400,
            "minimum_size_assumption": 5})
        markets = {}
        for mid, outcome, raw in src.execute("SELECT market_id,outcome,raw_gamma_json FROM markets"):
            m = json.loads(raw)
            slug = m.get("slug", "")
            try:
                start = int(slug.rsplit("-", 1)[1])
                coin = slug.split("-")[0].upper()
                if "updown-15m-" not in slug or outcome not in ("Up", "Down"):
                    continue
            except (ValueError, IndexError):
                continue
            markets[mid] = (coin, start, outcome.upper(), slug)
            store.market({"market": mid, "coin": coin, "start": start, "end": start+900,
                          "slug": slug, "source": "Aliplayer BBO"})
            store.db.execute("UPDATE markets SET outcome=?,resolved_at=? WHERE id=?",
                             (outcome.upper(), start+900+86400, mid))
        store.db.commit()
        latest = {}
        cursor = src.execute("""SELECT ts_ms,market_id,side,bid,ask,bid_size,ask_size,local_recv_ts_ns
                                FROM quotes ORDER BY local_recv_ts_ns,market_id,side""")
        for ms, mid, side, bid, ask, bs, az, recv in cursor:
            if mid not in markets or side not in ("Up", "Down"):
                continue
            coin, start, _, _ = markets[mid]
            ts = recv/1e9
            if not start <= ts < start+900 or not start*1000 <= ms < (start+900)*1000:
                counts["outside_market"] += 1
                continue
            state = latest.setdefault(mid, {})
            if not 0 <= ts-ms/1000 <= max_age:
                state.pop(side, None)
                counts["invalid_or_stale_source_time"] += 1
                continue
            # An empty ask invalidates the previous quote for this side.
            if ask is None or az is None or not 0 < ask < 1 or az <= 0:
                state.pop(side, None)
                counts["empty_ask"] += 1
                continue
            bids = ([{"price": bid, "size": bs}] if bid is not None and bs is not None
                    and 0 < bid < 1 and bs > 0 else [])
            if bids and bid > ask:
                state.pop(side, None)
                counts["crossed"] += 1
                continue
            state[side] = (ts, {"bids": bids, "asks": [{"price": ask, "size": az}]}, ms/1000)
            if any(s not in state or ts-state[s][0] > max_age or ts-state[s][2] > max_age for s in ("Up", "Down")):
                continue
            row = {"market": mid, "coin": coin, "ts": ts, "start": start, "end": start+900,
                   "fee_rate": fee_rate, "underlying": None,
                   "up": state["Up"][1], "down": state["Down"][1]}
            store.db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)",
                             (mid, ts, json.dumps(row, separators=(",", ":"))))
            counts["paired_bbo_rows"] += 1
        store.db.commit()
        counts["verified_markets"] = len(markets)
    finally:
        store.close()
        src.close()
    return dict(counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("--output", required=True)
    p.add_argument("--fee-rate", required=True, type=float)
    p.add_argument("--max-age", type=float, default=2)
    a = p.parse_args()
    print(json.dumps(convert(a.source, a.output, a.fee_rate, a.max_age)))
