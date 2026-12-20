"""Research-only quote persistence study. Requires duckdb; never writes validation data."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import duckdb


def analyze(root, start=None, stop=None):
    root = Path(root)
    manifest = json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    if manifest["errors"]:
        raise ValueError("Incomplete archive download")
    paths = [str(p) for p in root.glob("date=*/*.parquet")]
    if len(paths) != len(manifest["files"]):
        raise ValueError("Archive file count differs from manifest")
    for item in manifest["files"]:
        path = root / item["file"].removeprefix("full/polymarket_ticks_ms/")
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != item["sha256"]:
                raise ValueError(f"Checksum mismatch: {path}")
    dates = [d for d in manifest["dates"] if (start is None or d >= start) and (stop is None or d < stop)]
    if not dates:
        raise ValueError("No dates in requested interval")
    by_day, totals = {}, {}
    for day in dates:
        day_paths = [str(p) for p in (root/f"date={day}").glob("*.parquet")]
        if not day_paths:
            raise ValueError(f"Missing date: {day}")
        result = analyze_paths(day_paths)
        by_day[day] = result
        for row in result["groups"]:
            key = (row["horizon_ms"], row["other_quote_age"])
            bucket = totals.setdefault(key, Counter())
            for field in ("signals", "observable", "entry_quote_survived", "affordable_quote"):
                bucket[field] += row[field]
    return {"revision": manifest["revision"], "dates": dates, "by_day": by_day,
            "groups": [{"horizon_ms": k[0], "other_quote_age": k[1], **v}
                       for k, v in sorted(totals.items())],
            "assumptions": "BTC fee rate 0.05. Latest received quote held up to 15 seconds. "
                "First cheap quote per market; prices at horizon are quote proxies, not fills. "
                "No depth, queue, settlement P&L or causal inference is established."}


def analyze_paths(paths):
    with duckdb.connect() as db:
        db.execute("SET threads=4")
        db.execute("SET memory_limit='2GB'")
        db.execute("""CREATE TABLE quotes AS
            SELECT market_slug AS market, asset_id, side_label AS side, source_ts_ms AS source,
                   min(ingest_ts_ms) AS received, best_ask AS ask
            FROM read_parquet(?, hive_partitioning=false)
            WHERE event_type='price_change' AND side_label IN ('UP','DOWN')
              AND best_ask > 0 AND best_ask < 1 AND asset_id IS NOT NULL
              AND source_ts_ms IS NOT NULL AND ingest_ts_ms IS NOT NULL
            GROUP BY market_slug,asset_id,side_label,source_ts_ms,best_ask""", [paths])
        quality = db.execute("""SELECT count(*), count(DISTINCT market),
            count(*) FILTER (WHERE received < source),
            quantile_cont(received-source, [0.5,0.95,0.99])
            FROM quotes""").fetchone()
        db.execute("""CREATE TABLE valid_markets AS
            SELECT market FROM quotes GROUP BY market
            HAVING count(DISTINCT asset_id)=2 AND count(DISTINCT side)=2
              AND count(DISTINCT CASE WHEN side='UP' THEN asset_id END)=1
              AND count(DISTINCT CASE WHEN side='DOWN' THEN asset_id END)=1""")
        coverage = db.execute("""SELECT strftime(to_timestamp(source/1000.0), '%Y-%m-%d') AS day,
            count(DISTINCT q.market) FROM quotes q JOIN valid_markets v USING(market)
            GROUP BY day ORDER BY day""").fetchall()
        # Select the first cheap quote per market. A second quote must have
        # already been received; later observations are labels only.
        rows = db.execute("""WITH firsts AS (
            SELECT *, CASE WHEN side='UP' THEN 'DOWN' ELSE 'UP' END AS other
            FROM quotes JOIN valid_markets USING(market) WHERE ask <= 0.20
              AND received >= try_cast(regexp_extract(market, '([0-9]+)$', 1) AS BIGINT)*1000
              AND received < (try_cast(regexp_extract(market, '([0-9]+)$', 1) AS BIGINT)+900)*1000
            QUALIFY row_number() OVER (PARTITION BY market ORDER BY received,source,side)=1
          ), signals AS (
            SELECT f.market, f.side, f.other, f.received AS signal, f.ask AS entry,
                   o.ask AS other_ask, f.received-o.received AS other_age
            FROM firsts f ASOF LEFT JOIN quotes o
            ON f.market=o.market AND f.other=o.side AND f.received>=o.received
            WHERE o.received IS NOT NULL AND f.received-o.received BETWEEN 0 AND 15000
          ), horizons AS (
            SELECT s.*, h.ms, s.signal+h.ms AS target FROM signals s
            CROSS JOIN (VALUES (1000),(3000),(10000)) h(ms)
          ), arrivals AS (
            SELECT h.*, a.ask AS arrival_entry, a.received AS entry_ts
            FROM horizons h ASOF LEFT JOIN quotes a
            ON h.market=a.market AND h.side=a.side AND h.target>=a.received
          ), hedges AS (
            SELECT a.*, o.ask AS hedge_ask, o.received AS hedge_ts
            FROM arrivals a ASOF LEFT JOIN quotes o
            ON a.market=o.market AND a.other=o.side AND a.target>=o.received
          )
          SELECT ms, CASE WHEN other_age<=1000 THEN '0-1s' WHEN other_age<=5000
                          THEN '1-5s' ELSE '5-15s' END AS age,
                 count(*) AS signals,
                 count(*) FILTER (WHERE target < (try_cast(regexp_extract(market, '([0-9]+)$', 1) AS BIGINT)+900)*1000
                    AND target-entry_ts BETWEEN 0 AND 15000
                    AND target-hedge_ts BETWEEN 0 AND 15000) AS observable,
                 count(*) FILTER (WHERE target < (try_cast(regexp_extract(market, '([0-9]+)$', 1) AS BIGINT)+900)*1000
                    AND target-entry_ts BETWEEN 0 AND 15000
                    AND arrival_entry<=entry) AS entry_quote_survived,
                 count(*) FILTER (WHERE target < (try_cast(regexp_extract(market, '([0-9]+)$', 1) AS BIGINT)+900)*1000
                    AND target-entry_ts BETWEEN 0 AND 15000
                    AND target-hedge_ts BETWEEN 0 AND 15000 AND arrival_entry<=entry
                    AND arrival_entry+hedge_ask
                      +0.05*(arrival_entry*(1-arrival_entry)+hedge_ask*(1-hedge_ask)) < 1)
                    AS affordable_quote
          FROM hedges GROUP BY ms,age ORDER BY ms,age""").fetchall()
    return {"quality": {"deduplicated_quotes": quality[0], "markets": quality[1],
                        "valid_market_count": sum(n for _, n in coverage),
                        "markets_by_source_day": dict(coverage),
                        "negative_ingest_lag": quality[2], "lag_ms_quantiles": quality[3]},
            "groups": [dict(zip(("horizon_ms", "other_quote_age", "signals", "observable",
                                 "entry_quote_survived", "affordable_quote"), row)) for row in rows]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", default="data/research-public/openmarket-quotes-30d")
    p.add_argument("--output", default="reports/openmarket-quote-persistence.json")
    p.add_argument("--start-date")
    p.add_argument("--stop-date", help="Exclusive UTC partition date")
    a = p.parse_args()
    result = analyze(a.root, a.start_date, a.stop_date)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"dates": len(result["dates"]), "groups": len(result["groups"]), "output": a.output}))
