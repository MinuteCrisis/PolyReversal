"""Audit the pinned ithiria894 public full-depth sample without importing it."""
import argparse
import hashlib
import json
from pathlib import Path

import duckdb

BOOK_SHA = "3ee22b0e2f6f72d8f81e19182daeb5df380b60b513efe5de2711cdbb1195b458"
TRADE_SHA = "05e2d4a63e9f2b6e12e1ad5230829f07b6803d2850b11ba064acdff5dd2d215c"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def audit(root):
    root = Path(root)
    books = root/"crypto_2026-07-14T12_books.parquet"
    trades = root/"crypto_2026-07-14T12_trades.parquet"
    if digest(books) != BOOK_SHA or digest(trades) != TRADE_SHA:
        raise ValueError("Sample checksum differs from pinned Hugging Face revision")
    with duckdb.connect() as db:
        row = db.execute("""SELECT count(*), count(DISTINCT market), count(DISTINCT asset_id),
            min(ev_ts),max(ev_ts), min(recv_ts-ev_ts/1000.0),max(recv_ts-ev_ts/1000.0),
            quantile_cont(recv_ts-ev_ts/1000.0,[.5,.95,.99]),
            count(*) FILTER (WHERE len(asks)>1), count(*) FILTER (WHERE len(bids)>1),
            count(*) FILTER (WHERE list_max(list_transform(bids,lambda x: try_cast(x.price AS DOUBLE))) >
                list_min(list_transform(asks,lambda x: try_cast(x.price AS DOUBLE)))),
            count(*) FILTER (WHERE len(asks)=0 OR len(bids)=0)
            FROM read_parquet(?)""", [str(books)]).fetchone()
        gaps = db.execute("""WITH gaps AS (SELECT recv_ts-lag(recv_ts) OVER
            (PARTITION BY market,asset_id ORDER BY recv_ts,source_rowid) AS gap
            FROM read_parquet(?)) SELECT quantile_cont(gap,[.5,.95,.99]),max(gap) FROM gaps""",
            [str(books)]).fetchone()
        trade_count = db.execute("SELECT count(*) FROM read_parquet(?)", [str(trades)]).fetchone()[0]
    return {"revision": "16f1ba8d8073d4eba275d75d71d81392d3e9e7c7",
            "credit": "Polymarket L2 Order Book Capture (ithiria894), CC BY 4.0",
            "books": dict(zip(("rows","markets","assets","min_event_ms","max_event_ms",
                "min_receive_lag_s","max_receive_lag_s","lag_quantiles_s","multi_ask",
                "multi_bid","crossed","empty_side"), row)),
            "receive_gap_quantiles_s": gaps[0], "max_receive_gap_s": gaps[1],
            "trades": trade_count, "scope": "One hour, 5m and 15m mixed. No outcome mapping or queue proof."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", default="data/research-public/ithiria894-16f1ba8d")
    p.add_argument("--output", default="reports/public-book-sample-audit.json")
    a = p.parse_args()
    result = audit(a.root)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["books"]))
