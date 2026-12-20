"""Import the pinned PolyOrderbooks 15m release into a separate research database."""
import argparse
import hashlib
import json
import math
import re
from collections import Counter
from itertools import groupby
from pathlib import Path

from .store import Store

REPO = "polyorderbooks/polymarket-crypto-updown-orderbooks-l2"
REVISION = "e71568052763479136bd1217a22021cef36be187"
SHA256 = "d86191506e416026f460338b1b238c628b3fcee37f468e646b3a2256bd0be959"
LICENSE = "CC BY 4.0"
LABEL_DELAY = 86400
SLUG = re.compile(r"^([a-z0-9]+)-updown-15m-(\d+)$")


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def levels(prices, sizes, reverse):
    if prices is None or sizes is None or len(prices) != len(sizes):
        raise ValueError("invalid ladder")
    result = []
    for p, s in zip(prices, sizes):
        if p is None or s is None or not math.isfinite(p) or not math.isfinite(s):
            raise ValueError("nonfinite level")
        # Boundary prices cannot be represented by the simulator.
        if not 0 < p < 1 or s <= 0:
            raise ValueError("invalid level")
        result.append({"price": p, "size": s})
    return sorted(result, key=lambda x: x["price"], reverse=reverse)


def paired_snapshot(rows, market, coin, start, end, fee_rate):
    """Accept only simultaneous, distinct outcome books; never forward-fill."""
    if len(rows) != 2 or {r[0] for r in rows} != {"UP", "DOWN"}:
        return None
    books = {}
    try:
        for side, crossed, bp, bs, ap, az in rows:
            if crossed is not False:
                return None
            bids, asks = levels(bp, bs, True), levels(ap, az, False)
            if bids and asks and bids[0]["price"] >= asks[0]["price"]:
                return None
            books[side.lower()] = {"bids": bids, "asks": asks}
    except (TypeError, ValueError):
        return None
    return {"market": market, "coin": coin, "start": start, "end": end,
            "fee_rate": fee_rate, "underlying": None, **books}


def import_file(path, output, fee_rate=0.05):
    import duckdb

    path, output = Path(path), Path(output)
    if not 0 <= fee_rate <= 1:
        raise ValueError("fee rate must be in [0,1]")
    if file_hash(path) != SHA256:
        raise ValueError("File SHA256 differs from pinned release")
    if output.exists():
        raise FileExistsError("Output already exists; choose a new research database")
    c = duckdb.connect()
    store = None
    counts = Counter()
    try:
        # Outcomes are used only to populate delayed market labels, never snapshots.
        meta = c.execute("""SELECT market_slug, coin, contract_length, token_id,
                  upper(outcome), is_winning_outcome, epoch(market_end_at)
                  FROM read_parquet(?) GROUP BY ALL""", [str(path)]).fetchall()
        grouped = {}
        for slug, coin, length, token, side, won, end in meta:
            grouped.setdefault(slug, []).append((coin, length, token, side, won, end))
        markets = {}
        for slug, items in grouped.items():
            match = SLUG.fullmatch(slug or "")
            if not match or len(items) != 2:
                counts["invalid_markets"] += 1
                continue
            coin = match[1]
            start = float(match[2])
            end = start + 900
            if (any(x[0] != coin or x[1] != "15m" or x[5] != end or not x[2]
                    or type(x[4]) is not bool for x in items)
                    or {x[3] for x in items} != {"UP", "DOWN"}
                    or len({x[2] for x in items}) != 2
                    or sum(x[4] for x in items) != 1):
                counts["invalid_markets"] += 1
                continue
            winner = next(x[3] for x in items if x[4])
            markets[slug] = (coin.upper(), start, end, winner, {x[3]: x[2] for x in items})
        store = Store(output)
        store.set_setting("polyorderbooks_provenance", {
            "repository": REPO, "revision": REVISION, "file": "updown_15m.parquet",
            "sha256": SHA256, "license": LICENSE, "assumed_fee_rate": fee_rate,
            "label_delay_seconds": LABEL_DELAY, "pairing": "exact captured_at",
            "citation": "PolyOrderbooks (2026), doi:10.5281/zenodo.22084114"})
        with store.db:
            for slug, (coin, start, end, winner, _) in markets.items():
                payload = {"market": slug, "coin": coin, "start": start, "end": end,
                           "slug": slug, "source": REPO}
                store.db.execute("INSERT INTO markets(id,payload,outcome,resolved_at) VALUES (?,?,?,?)",
                                 (slug, json.dumps(payload), winner, end + LABEL_DELAY))
        counts["markets"] = len(markets)
        cursor = c.execute("""SELECT market_slug, epoch(captured_at), upper(outcome),
                   token_id, crossed, bid_prices, bid_sizes, ask_prices, ask_sizes
                   FROM read_parquet(?) ORDER BY market_slug, captured_at, outcome""", [str(path)])

        def stream():
            while batch := cursor.fetchmany(2000):
                yield from batch

        with store.db:
            for (slug, ts), group in groupby(stream(), key=lambda r: (r[0], r[1])):
                rows = list(group)
                if slug not in markets:
                    continue
                coin, start, end, _, tokens = markets[slug]
                if ts is None or not start <= ts < end:
                    counts["outside_window"] += 1
                    continue
                if any(tokens.get(r[2]) != r[3] for r in rows):
                    counts["invalid_pair"] += 1
                    continue
                snap = paired_snapshot([(r[2], *r[4:]) for r in rows],
                                       slug, coin, start, end, fee_rate)
                if snap is None:
                    counts["invalid_or_crossed_pair"] += 1
                    continue
                snap["ts"] = ts
                store.db.execute("INSERT INTO snapshots VALUES (?,?,?)",
                                 (slug, ts, json.dumps(snap, separators=(",", ":"))))
                counts["snapshots"] += 1
        return dict(counts)
    finally:
        if store is not None:
            store.close()
        c.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--fee-rate", type=float, default=0.05,
                   help="Assumed taker rate; not supplied by the dataset")
    args = p.parse_args()
    print(json.dumps(import_file(args.file, args.db, args.fee_rate), indent=2))


if __name__ == "__main__":
    main()
