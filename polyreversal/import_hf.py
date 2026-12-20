"""Import Kresmion minute-poll books with verified Polymarket outcomes."""
import argparse
import concurrent.futures
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .historical import stamp
from .store import Store


def metadata(ids):
    query = urllib.parse.urlencode([("closed", "true"), ("limit", "100")] +
                                  [("condition_ids", x) for x in ids])
    url = "https://gamma-api.polymarket.com/markets?"+query
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=40) as response:
                return json.load(response)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def get_metadata(ids, cache):
    known = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    missing = [x for x in ids if x not in known]
    batches = [missing[i:i+40] for i in range(0, len(missing), 40)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for batch, result in zip(batches, pool.map(metadata, batches)):
            for m in result:
                condition = m.get("conditionId")
                if condition in batch:
                    known[condition] = m
            # Persist progress so interrupted imports can resume.
            cache.write_text(json.dumps(known), encoding="utf-8")
    return known


def resolved_market(m):
    if not m or not m.get("closed") or m.get("umaResolutionStatus") != "resolved":
        return None
    try:
        labels = json.loads(m["outcomes"])
        prices = [float(x) for x in json.loads(m["outcomePrices"])]
        tokens = json.loads(m["clobTokenIds"])
        if set(x.upper() for x in labels) != {"UP", "DOWN"} or sorted(prices) != [0, 1]:
            return None
        sides = {label.upper(): str(token) for label,token in zip(labels, tokens)}
        return sides, labels[prices.index(1)].upper()
    except (KeyError, ValueError, TypeError):
        return None


def import_coin(directory, coin, store, fee_rate, cache, mirror_missing=False):
    import duckdb
    db = duckdb.connect()
    try:
        snaps = str(directory/f"polymarket_{coin}_15m_snapshots.csv")
        books = str(directory/f"polymarket_{coin}_15m_orderbook.csv")
        markets = db.execute("""SELECT DISTINCT market_id,condition_id,slug,window_start_unix
            FROM read_csv(?, all_varchar=true, ignore_errors=true, max_line_size=5000000)
            WHERE market_type='15m' AND regexp_full_match(condition_id, '0x[0-9a-fA-F]{64}')
              AND try_cast(window_start_unix AS BIGINT) IS NOT NULL""", [snaps]).fetchall()
        meta = get_metadata([r[1] for r in markets], cache)
        valid = {}
        for market_id, condition, slug, start in markets:
            resolved = resolved_market(meta.get(condition))
            if resolved is None:
                continue
            sides, outcome = resolved
            start = float(start)
            valid[market_id] = (condition, sides, start)
            store.market({"market": condition, "coin": coin.upper(), "start": start, "end": start+900,
                          "slug": slug, "source": "Kresmion", "mirrored": mirror_missing})
            # The archive lacks verified resolution times. Delay label availability
            # by 24h to avoid using outcomes prematurely in training folds.
            with store.db:
                store.db.execute("UPDATE markets SET outcome=?,resolved_at=? WHERE id=?",
                                 (outcome, start+900+86400, condition))
        cursor = db.execute("""SELECT market_id,collection_timestamp_utc,token_id,side,
            list(struct_pack(price := try_cast(price AS DOUBLE), size := try_cast(size AS DOUBLE))
                 ORDER BY try_cast(level AS INTEGER)) AS levels
            FROM read_csv(?, all_varchar=true, ignore_errors=true, max_line_size=5000000)
            WHERE regexp_full_match(collection_timestamp_utc,
                  '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
            GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""", [books])
        count = 0
        current, levels = None, {}
        def save(key, data):
            nonlocal count
            market_id, ts = key
            if market_id not in valid:
                return
            condition, sides, start = valid[market_id]
            t = stamp(ts)
            if not start <= t < start+900:
                return
            def book(token):
                return {side+"s": [{"price": x["price"], "size": x["size"]}
                    for x in data.get((token, side), []) if x["price"] is not None and x["size"] is not None
                    and 0 < x["price"] < 1 and x["size"] > 0] for side in ("bid", "ask")}
            up, down = book(sides["UP"]), book(sides["DOWN"])
            if mirror_missing and all(up[k] for k in ("asks", "bids")) and not any(down.values()):
                def mirror(levels):
                    return [{"price": round(1-x["price"], 8), "size": x["size"]} for x in levels]
                down = {"asks": mirror(up["bids"]), "bids": mirror(up["asks"])}
            if not all(b[k] for b in (up, down) for k in ("asks", "bids")):
                return
            row = {"market": condition, "coin": coin.upper(), "ts": t, "start": start,
                   "end": start+900, "fee_rate": fee_rate, "underlying": None, "up": up, "down": down}
            store.db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)",
                             (condition, t, json.dumps(row, separators=(",", ":"))))
            count += 1
        while batch := cursor.fetchmany(2000):
            for market_id, ts, token, side, values in batch:
                key = (market_id, ts)
                if current is not None and key != current:
                    save(current, levels)
                    levels = {}
                current = key
                levels[(str(token), side)] = values
        if current is not None:
            save(current, levels)
        store.db.commit()
        return {"markets": len(markets), "resolved": len(valid), "snapshots": count}
    finally:
        db.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--directory", type=Path, default=Path("data/kresmion-15m"))
    p.add_argument("--db", default="data/historical-kresmion.sqlite")
    p.add_argument("--coins", default="btc,eth,sol,xrp")
    p.add_argument("--fee-rate", type=float, default=.05)
    p.add_argument("--mirror-missing", action="store_true",
                   help="Infer complementary quotes when only the Up token was recorded")
    args = p.parse_args()
    if not 0 <= args.fee_rate <= 1:
        p.error("Invalid fee rate")
    store = Store(args.db)
    try:
        for coin in args.coins.split(","):
            if coin not in ("btc", "eth", "sol", "xrp"):
                p.error("Invalid coin")
            result = import_coin(args.directory, coin, store, args.fee_rate,
                                 args.directory/("gamma-"+coin+".json"), args.mirror_missing)
            print(coin, result, flush=True)
    finally:
        store.close()


if __name__ == "__main__":
    main()
