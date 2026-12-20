"""Price-only screening of Kresmion's minute snapshots. No fill claims."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from .historical import stamp
from .models import fee, max_buy_price


def screen(rows, entry=.20, target=.80, rate=.05, max_gap=120):
    markets = defaultdict(list)
    for market, coin, start, ts, bid, ask in rows:
        if bid is not None and ask is not None and 0 < bid < ask < 1 and start <= ts < start+900:
            markets[(market, coin, start)].append((ts, bid, ask))
    counts = defaultdict(lambda: defaultdict(int))
    for (market, coin, start), history in markets.items():
        history.sort()
        c = counts[coin]
        c["markets_with_quotes"] += 1
        candidate = None
        for i, (ts, bid, ask) in enumerate(history):
            if start+900-ts < 300:
                break
            choices = [(ask, "UP"), (1-bid, "DOWN")]
            price, side = min(choices)
            if price <= entry:
                candidate = (i, price, side)
                break
        if candidate is None:
            continue
        i, limit, side = candidate
        c["signals"] += 1
        if i+1 >= len(history) or history[i+1][0]-history[i][0] > max_gap:
            c["missing_next_quote"] += 1
            continue
        _, bid, ask = history[i+1]
        entry_price = ask if side == "UP" else 1-bid
        if entry_price > limit+1e-9:
            c["entry_quote_missed"] += 1
            continue
        c["entry_quote_confirmed"] += 1
        hedge_limit = max_buy_price(target-entry_price-fee(1, entry_price, rate), rate)
        previous = history[i+1][0]
        hit = False
        complete = True
        for ts, bid, ask in history[i+2:]:
            if ts-previous > max_gap:
                complete = False
            previous = ts
            opposite_ask = 1-bid if side == "UP" else ask
            if complete and opposite_ask <= hedge_limit:
                hit = True
                break
        if hit:
            c["hedge_quote_reached"] += 1
        elif not complete or start+900-previous > max_gap:
            c["hedge_censored"] += 1
        else:
            c["hedge_quote_not_seen"] += 1
    return {k: dict(v) for k,v in counts.items()}


def main():
    import duckdb
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--fee-rate", type=float, default=.05)
    args = p.parse_args()
    db = duckdb.connect()
    try:
        rows = db.execute("""SELECT market_id, upper(asset), try_cast(window_start_unix AS BIGINT),
            epoch(try_cast(collection_timestamp_utc AS TIMESTAMPTZ)),
            try_cast(best_bid AS DOUBLE), try_cast(best_ask AS DOUBLE)
            FROM read_csv(?, all_varchar=true, ignore_errors=true, max_line_size=5000000)
            WHERE market_type='15m' AND try_cast(window_start_unix AS BIGINT) IS NOT NULL
              AND try_cast(collection_timestamp_utc AS TIMESTAMPTZ) IS NOT NULL""",
            [[str(f) for f in args.files]]).fetchall()
        result = {"by_coin": screen(rows, rate=args.fee_rate),
                  "assumed_fee_rate": args.fee_rate,
                  "warning": "Minute quotes only. Down prices are mirrored from Up. No executable depth or fills established."}
        print(json.dumps(result, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
