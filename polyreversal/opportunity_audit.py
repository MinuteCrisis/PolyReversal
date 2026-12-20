"""Audit first eligible signals, including unfilled entries and failed hedges."""
import argparse
import json
import sqlite3
import time
from collections import defaultdict
from dataclasses import asdict
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator


def first_signal(history, config):
    for i, s in enumerate(history):
        if s.end-s.ts < config.min_remaining:
            break
        if any(s.book(side).asks and s.book(side).asks[0].price <= config.entry
               for side in ("UP", "DOWN")):
            return i
    return None


def audit_market(history, outcome, config=Config(), max_gap=15):
    """Replay one market with isolated capital. Incomplete paths remain censored."""
    if max_gap <= 0:
        raise ValueError("max_gap must be positive")
    history = sorted(history, key=lambda s: s.ts)
    i = first_signal(history, config)
    if i is None:
        return None
    s = history[i]
    price, side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                      if s.book(k).asks and s.book(k).asks[0].price <= config.entry)
    base = {"market": s.market, "coin": s.coin, "signal_ts": s.ts, "side": side,
            "features": {"entry_price": price, "remaining": (s.end-s.ts)/900}}
    tail = history[i:]
    gap = max([s.end-tail[-1].ts] + [b.ts-a.ts for a,b in zip(tail, tail[1:])])
    if gap > max_gap:
        return {**base, "status": "incomplete_path", "largest_gap": gap}
    if outcome not in ("UP", "DOWN"):
        return {**base, "status": "unresolved"}
    result = Simulator(config).run(history, {s.market: outcome}, audit=True)
    events = result["execution_audit"]
    names = {e["event"] for e in events}
    trades = result["trade_details"]
    if not trades:
        reason = ("entry_unfilled" if "entry_unfilled" in names else
                  "entry_expired" if "entry_expired" in names else "entry_blocked")
        return {**base, "status": reason, "filled": False, "pnl": 0.0}
    trade = trades[0]
    if trade["completed_pair"]:
        reason = "completed_pair"
    elif trade["reason"] == "risk_exit":
        reason = "risk_exit"
    elif "hedge_requested" in names:
        reason = "unhedged_after_attempt"
    else:
        reason = "hedge_target_not_observed"
    return {**base, "status": reason, "filled": True, "pnl": trade["pnl"]}


def summarize(records):
    included = [r for r in records if "pnl" in r]
    filled = [r for r in included if r["filled"]]
    groups = defaultdict(lambda: {"signals": 0, "pnl": 0.0})
    for r in records:
        g = groups[r["status"]]
        g["signals"] += 1
        g["pnl"] += r.get("pnl", 0)
    pnl = sum(r["pnl"] for r in included)
    return {"eligible_signals": len(included), "filled": len(filled),
            "censored": len(records)-len(included), "net_pnl": pnl,
            "net_pnl_per_eligible_signal": pnl/len(included) if included else None,
            "by_result": dict(groups)}


def run(path, start=None, end=None, max_gap=15, config=Config()):
    end = time.time() if end is None else end
    records = []
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        if start is None:
            row = db.execute("SELECT value FROM settings WHERE key='bot_started'").fetchone()
            start = json.loads(row[0]) if row else db.execute("SELECT min(ts) FROM snapshots").fetchone()[0]
        if start is None or start > end:
            return {"status": "empty_window"}
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at
            FROM snapshots s LEFT JOIN markets m ON m.id=s.market
            WHERE s.ts>=? AND s.ts<=? ORDER BY s.market,s.ts""", (start, end))
        for _, group in groupby(cursor, key=lambda r: r[0]):
            rows = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in rows]
            outcome = rows[0][2] if rows[0][3] is not None and rows[0][3] <= end else None
            result = audit_market(history, outcome, config, max_gap)
            if result:
                if outcome is not None:
                    result["available"] = rows[0][3]
                records.append(result)
    by_coin = {coin: summarize([r for r in records if r["coin"] == coin])
               for coin in sorted({r["coin"] for r in records})}
    return {"status": "evaluated", "start": start, "end": end, "max_gap": max_gap,
            "config": asdict(config), "overall": summarize(records), "by_coin": by_coin,
            "signals": records,
            "warning": "Each market uses isolated capital. Incomplete paths are excluded, "
                       "which can bias results. Fills are simulated; portfolio constraints are omitted."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--start", type=float)
    p.add_argument("--end", type=float)
    p.add_argument("--max-gap", type=float, default=15)
    p.add_argument("--output", default="reports/opportunity-audit.json")
    a = p.parse_args()
    result = run(a.db, a.start, a.end, a.max_gap)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result.get("overall", result), indent=2))


if __name__ == "__main__":
    main()
