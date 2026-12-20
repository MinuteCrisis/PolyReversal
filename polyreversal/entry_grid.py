"""Explore entry and pair-price thresholds using chronological validation."""
import argparse
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .predictor import opportunities
from .simulator import Config


def summarize(rows):
    n = len(rows)
    fills = sum(r["filled"] for r in rows)
    hits = sum(r["success"] for r in rows)
    pnl = sum(r["pnl"] for r in rows)
    return {"signals": n, "filled": fills, "profitable_pairs": hits,
            "precision_per_signal": hits/n if n else None,
            "precision_per_fill": hits/fills if fills else None,
            "net_pnl_per_signal": pnl/n if n else None, "net_pnl": pnl}


def run(db_path):
    histories, outcomes, times = [], {}, {}
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        for market, outcome, available in db.execute(
                "SELECT id,outcome,resolved_at FROM markets WHERE outcome IS NOT NULL"):
            history = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if history:
                histories.append(history)
                outcomes[market] = outcome
                times[market] = available or 0
    periods = sorted({h[0].start for h in histories})
    if len(periods) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(.7*len(periods))]
    results = {}
    for entry in (.20, .25, .30):
        for target in (.80, .85, .90):
            config = replace(Config(), entry=entry, pair_target=target)
            records = []
            for h in histories:
                records.extend(opportunities(h, outcomes, times, config, max_gap=15))
            results[(entry, target)] = records
    def block(key, future):
        return [r for r in results[key] if (r["start"] >= cutoff) == future]
    # Use the earlier block to choose one rule. The later block is reported once.
    baseline = summarize(block((.20, .80), False))
    choices, validation = [], {}
    for key in results:
        m = summarize(block(key, False))
        validation[str(key)] = m
        if (m["signals"] >= .8*baseline["signals"] and m["precision_per_signal"] is not None
                and m["precision_per_signal"] > (baseline["precision_per_signal"] or 0)
                and m["net_pnl"] >= baseline["net_pnl"]):
            choices.append((m["precision_per_signal"], m["net_pnl"], key))
    chosen = max(choices)[2] if choices else (.20, .80)
    return {"status": "exploratory", "cutoff": cutoff, "earlier_block": validation,
            "selected": list(chosen), "alternative_passed_selection": bool(choices),
            "later_baseline": summarize(block((.20, .80), True)),
            "later_selected": summarize(block(chosen, True)),
            "warning": "Small correlated samples. Earlier outcomes are used for rule selection. "
                       "Changing pair target changes profit per completed pair."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    result = run(args.db)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
