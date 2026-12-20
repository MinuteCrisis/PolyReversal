"""Compare two frozen entry rules on common historical coverage."""
import argparse
import json
import random
import sqlite3
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from .entry_grid import summarize
from .models import Snapshot
from .predictor import opportunities
from .simulator import Config


def compare(db_path, baseline, candidate, max_gap=120):
    histories, outcomes, times = [], {}, {}
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        for market, outcome, available in db.execute(
                "SELECT id,outcome,resolved_at FROM markets WHERE outcome IS NOT NULL"):
            h = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if h:
                histories.append(h)
                outcomes[market] = outcome
                times[market] = available or 0
    records = []
    for settings in (baseline, candidate):
        config = replace(Config(), **settings)
        rows = []
        for h in histories:
            rows.extend(opportunities(h, outcomes, times, config, max_gap=max_gap))
        records.append({r["market"]: r for r in rows})
    reports = {}
    for gap in (15, 30, 60, 120):
        if gap > max_gap:
            continue
        a, b = [{m:r for m,r in d.items() if r["largest_post_signal_gap_seconds"] <= gap}
                for d in records]
        common = set(a) & set(b)
        union = set(a) | set(b)
        blocks = defaultdict(list)
        for market in union:
            x, y = a.get(market), b.get(market)
            start = (x or y)["start"]
            blocks[int(start)//86400].append((x, y))
        daily = list(blocks.values())
        rng = random.Random(42)
        differences = []
        for _ in range(1000):
            sampled = [pair for block in rng.choices(daily, k=len(daily)) for pair in block] if daily else []
            if sampled:
                differences.append(sum((y["pnl"] if y else 0)-(x["pnl"] if x else 0)
                                       for x,y in sampled)/len(sampled))
        differences.sort()
        reports[str(gap)] = {"baseline": summarize(list(a.values())),
            "candidate": summarize(list(b.values())), "union_markets": len(union),
            "common_markets": len(common),
            "common_baseline": summarize([a[m] for m in common]),
            "common_candidate": summarize([b[m] for m in common]),
            "pnl_delta_per_union_market": (sum(r["pnl"] for r in b.values())
                                           - sum(r["pnl"] for r in a.values()))/len(union) if union else None,
            "daily_block_bootstrap_95": [differences[24], differences[974]] if differences else None}
    return {"markets_with_books": len(histories), "baseline_settings": baseline,
            "candidate_settings": candidate, "by_max_gap_seconds": reports,
            "warning": "Retrospective top-of-book simulation. Excluding incomplete paths can bias results. "
                       "Missing signals count as zero P&L in union comparisons."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--artifact", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    artifact = json.loads(Path(args.artifact).read_text(encoding="utf-8"))
    result = compare(args.db, artifact["baseline"], artifact["candidate"])
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
