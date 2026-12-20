"""Test a fixed causal ADX entry gate on recorded first signals."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .indicator_report import summarize
from .models import Snapshot
from .opportunity_audit import audit_market, first_signal
from .simulator import Config


def decision(history, config=Config(), threshold=25):
    if any(a.ts > b.ts for a,b in zip(history, history[1:])):
        raise ValueError("History must be chronological")
    index = first_signal(history, config)
    if index is None:
        return None
    current = history[index]
    # summarize accepts only the as-of prefix and the active market.
    assets = summarize(history[:index+1], current.ts)
    asset = assets.get(current.coin)
    adx = asset["indicators"]["adx"] if asset else None
    refs = [s.ts for s in history[:index+1] if s.market == current.market
            and s.reference_source == current.reference_source and s.underlying is not None
            and s.ts >= current.ts-280]
    continuous = (current.reference_source is not None and current.underlying is not None
                  and bool(refs) and refs[-1] == current.ts and len(refs) > 1
                  and all(s.reference_source == current.reference_source and s.underlying is not None
                          for s in history[:index+1] if s.market == current.market
                          and s.ts >= current.ts-280)
                  and all(b-a <= 15 for a,b in zip(refs, refs[1:])))
    return {"ts": current.ts, "adx": adx, "source": asset["source"] if asset else None,
            "take": continuous and adx is not None and adx <= threshold}


def run(path, hours=6, threshold=25, max_gap=15):
    if hours <= 0 or not 0 <= threshold <= 100 or max_gap <= 0:
        raise ValueError("Invalid study parameters")
    now = time.time()
    records = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at
            FROM snapshots s JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=?
            AND m.resolved_at<=? ORDER BY s.market,s.ts""", (now-hours*3600, now, now))
        for _, group in groupby(cursor, key=lambda r: r[0]):
            rows = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in rows]
            choice = decision(history, threshold=threshold)
            if choice is None:
                continue
            outcome = audit_market(history, rows[0][2], max_gap=max_gap)
            if outcome is None:
                continue
            records.append({**choice, "market": rows[0][0], "coin": history[0].coin,
                            "available": rows[0][3], "status": outcome["status"],
                            "pnl": outcome.get("pnl")})
    periods = sorted({int(r["ts"]//900) for r in records})
    if len(periods) < 10:
        return {"status": "insufficient_intervals", "signals": len(records)}
    cutoff = periods[int(.7*len(periods))]*900
    # No training labels are used. The fixed rule is evaluated on the last 30%.
    test = [r for r in records if r["ts"] >= cutoff]
    valid = [r for r in test if r["pnl"] is not None]
    selected = [r for r in valid if r["take"]]
    baseline = sum(r["pnl"] for r in valid)
    gated = sum(r["pnl"] for r in selected)
    return {"status": "evaluated", "cutoff": cutoff, "threshold": threshold,
            "test_signals": len(valid), "censored": len(test)-len(valid),
            "selected": len(selected), "baseline_pnl": baseline, "gated_pnl": gated,
            "baseline_per_eligible": baseline/len(valid) if valid else None,
            "gated_per_eligible": gated/len(valid) if valid else None,
            "warning": "Fixed exploratory ADX gate, isolated simulated markets. Missing reference "
                       "data abstains. Incomplete paths are censored; shared capital and actual "
                       "execution are unverified. No policy is promoted."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--threshold", type=float, default=25)
    a = p.parse_args()
    print(json.dumps(run(a.db, a.hours, a.threshold), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
