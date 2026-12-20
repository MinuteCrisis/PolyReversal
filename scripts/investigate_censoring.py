"""Explain every censored first-signal path against the pinned raw release."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from polyreversal.import_polyorderbooks import file_hash, SHA256, paired_snapshot


def gap_cause(reasons):
    if reasons.get("valid_raw_pair", 0):
        return "importer_omission_candidate"
    return "source_invalid_pairs" if reasons else "no_source_capture"


def explain(imported, raw, study, max_gap=15):
    import duckdb

    if file_hash(raw) != SHA256:
        raise ValueError("Raw release checksum mismatch")
    signals = {r["market"]: r for r in json.loads(Path(study).read_text(encoding="utf-8"))["records"]
               if r["status"] == "censored"}
    with closing(sqlite3.connect(Path(imported).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        books = {m: [t for (t,) in db.execute("SELECT ts FROM snapshots WHERE market=? ORDER BY ts", (m,))]
                 for m in signals}
        meta = {m: json.loads(p) for m,p in db.execute("SELECT id,payload FROM markets")}
    raw_times = defaultdict(dict)
    with duckdb.connect() as db:
        cursor = db.execute("""SELECT market_slug,epoch(captured_at),upper(outcome),token_id,crossed,
             bid_prices,bid_sizes,ask_prices,ask_sizes FROM read_parquet(?)
             ORDER BY market_slug,captured_at,outcome""", [str(raw)])
        def rows():
            while batch := cursor.fetchmany(2000):
                yield from batch
        for (market, ts), group in groupby(rows(), key=lambda r:(r[0],r[1])):
            if market not in signals or ts is None:
                continue
            group = list(group)
            start, end = meta[market]["start"], meta[market]["end"]
            if not start <= ts < end:
                continue
            sides = {r[2] for r in group}
            if len(group) != 2 or sides != {"UP","DOWN"}:
                why = "missing_or_duplicate_side"
            elif any(r[4] is not False for r in group):
                why = "source_crossed_flag"
            elif len({r[3] for r in group}) != 2:
                why = "duplicate_token"
            elif paired_snapshot([(r[2],*r[4:]) for r in group], market, meta[market]["coin"],
                                 start, end, .05) is None:
                why = "invalid_ladder_or_crossed_book"
            else:
                why = "valid_raw_pair"
            raw_times[market][ts] = why
    output, totals = [], Counter()
    for market, signal in signals.items():
        start, end = signal["ts"], meta[market]["end"]
        stamps = [t for t in books[market] if start <= t < end]
        edges = [start]+stamps+[end]
        gaps = []
        for a,b in zip(edges,edges[1:]):
            if b-a <= max_gap:
                continue
            reasons = Counter(why for t,why in raw_times[market].items() if a < t < b)
            kind = gap_cause(reasons)
            location = "tail" if b == end else "internal"
            gaps.append({"from":a,"to":b,"seconds":b-a,"location":location,
                         "cause":kind,"raw_counts":dict(reasons)})
            totals[kind+"_gaps"] += 1
        categories = sorted({g["cause"] for g in gaps})
        locations = sorted({g["location"] for g in gaps})
        totals["signals:"+("+".join(categories) or "unexplained")] += 1
        totals["locations:"+("+".join(locations) or "none")] += 1
        output.append({"market":market,"coin":signal["coin"],"signal_ts":start,
                       "end":end,"gaps":gaps,"causes":categories,"locations":locations})
    return {"signals":len(signals),"totals":dict(totals),"paths":output,
            "warning":"Raw valid pairs inside a gap are candidates for importer investigation. "
                      "Absent capture does not establish why the provider did not capture it."}


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--raw",default="data/polyorderbooks/updown_15m.parquet")
    p.add_argument("--study",default="reports/historical-reversal-stats.json")
    p.add_argument("--output",default="reports/censor-root-causes.json")
    a=p.parse_args()
    r=explain(a.db,a.raw,a.study)
    Path(a.output).write_text(json.dumps(r,indent=2),encoding="utf-8")
    print(json.dumps(r["totals"]))
