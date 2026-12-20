"""Audit a locally downloaded Obadiaha order-book partition without inventing token sides."""
import argparse
import json
from pathlib import Path

import duckdb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("books")
    parser.add_argument("--output", default="reports/obadiaha-book-audit.json")
    args = parser.parse_args()
    with duckdb.connect() as db:
        db.execute("CREATE TABLE b AS SELECT * FROM read_parquet(?)", [args.books])
        summary = db.execute("""SELECT count(*), count(DISTINCT market_id),
          count(DISTINCT token_id), min(timestamp), max(timestamp),
          count(*) FILTER (WHERE best_bid > best_ask),
          count(*) FILTER (WHERE bid_levels IS NULL OR ask_levels IS NULL),
          count(*) FILTER (WHERE market_id LIKE '%-15m-%') FROM b""").fetchone()
        assets = dict(db.execute("SELECT asset,count(*) FROM b GROUP BY asset").fetchall())
        cadence = db.execute("""WITH d AS (SELECT epoch(timestamp-lag(timestamp) OVER
           (PARTITION BY market_id,token_id ORDER BY timestamp)) AS seconds FROM b)
           SELECT quantile_cont(seconds,[0.5,0.95,0.99]) FROM d WHERE seconds IS NOT NULL""").fetchone()[0]
        levels = db.execute("""SELECT avg(json_array_length(bid_levels)),
            avg(json_array_length(ask_levels)) FROM b""").fetchone()
    report = dict(zip(("rows","markets","tokens","first","last","crossed","null_levels","rows_15m"), summary))
    report.update(assets=assets, interval_seconds_quantiles=cadence, mean_levels=levels,
                  limitation="Token side mapping and fee rates require separate verification.")
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
