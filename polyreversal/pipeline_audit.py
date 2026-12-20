"""Independent, read-only checks of paper trading stages."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .models import Snapshot
from .reconcile import reconcile
from .shadow_fill_audit import check_fill

STAGES = ("data", "reference", "signals", "execution", "hedges", "accounting")


def result(checked, errors, missing=0, **details):
    status = "failed" if errors else "insufficient" if not checked or missing else "passed"
    return {"status": status, "checked": checked, "missing": missing, "errors": errors, **details}


def data_stage(db, start, end):
    counts, errors = Counter(), []
    for coin, stamp, payload in db.execute("""SELECT json_extract(payload,'$.coin'),ts,payload
            FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts""", (start, end)):
        try:
            s = Snapshot.parse(json.loads(payload))
            if s.ts != stamp:
                errors.append({"market": s.market, "issue": "timestamp_mismatch"})
            counts[coin] += 1
        except (ValueError, TypeError, KeyError) as exc:
            errors.append({"ts": stamp, "issue": type(exc).__name__})
    return result(sum(counts.values()), errors, by_coin=dict(counts),
                  note="Validates saved snapshots, not feed alignment or receipt latency.")


def reference_stage(db, start, end):
    sources = dict(db.execute("""SELECT coalesce(json_extract(payload,'$.reference_source'),'missing'),count(*)
        FROM snapshots WHERE ts>? AND ts<=? GROUP BY 1""", (start, end)))
    aligned = sources.get("chainlink_twap", 0)
    status = "insufficient" if not aligned else "passed" if aligned == sum(sources.values()) else "partial"
    return {"status": status, "aligned_snapshots": aligned,
            "sources": sources, "note": "Source labels alone do not establish exact settlement or receipt timing."}


def signal_stage(trades, positions, db=None, config=None):
    errors, checked, missing = [], 0, 0
    for trade in [*trades, *positions]:
        timeline = trade.get("timeline", [])
        if not timeline:
            missing += 1
            continue
        checked += 1
        if db is not None and config is not None:
            row = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                             (trade["market"], timeline[0]["ts"])).fetchone()
            if row is None:
                missing += 1
            else:
                s = Snapshot.parse(json.loads(row[0]))
                asks = s.book(trade["side"]).asks
                if not asks or asks[0].price > config.entry+1e-9 or s.end-s.ts < config.min_remaining:
                    errors.append({"market": trade["market"], "issue": "entry_rule_mismatch"})
        if any(b["ts"] < a["ts"] for a, b in zip(timeline, timeline[1:])):
            errors.append({"market": trade["market"], "issue": "out_of_order_timeline"})
        for fill in trade.get("fills", []):
            if fill.get("leg") == "entry" and fill["ts"] < timeline[0]["ts"]:
                errors.append({"market": trade["market"], "issue": "entry_before_signal"})
    return result(checked, errors, missing, note="Checks recorded timelines and entry price/time bounds. Unfilled signals are not stored here.")


def execution_stage(db, trades, positions):
    checked = missing = 0
    errors = []
    for trade in [*trades, *positions]:
        fills = trade.get("fills", [])
        if not fills:
            missing += 1
        for fill in fills:
            row = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                             (trade["market"], fill["ts"])).fetchone()
            if row is None or not fill.get("levels"):
                missing += 1
                continue
            checked += 1
            problems = check_fill(fill, Snapshot.parse(json.loads(row[0])))
            if problems:
                errors.append({"market": trade["market"], "ts": fill["ts"], "issues": problems})
    return result(checked, errors, missing, note="Individual displayed depth and fees only. Queue and real fills remain unverified.")


def hedge_stage(trades, positions):
    checked = missing = 0
    errors = []
    outcomes = {}
    for trade in trades:
        if "pnl" not in trade:
            missing += 1
            continue
        key = "paired" if trade.get("completed_pair") else trade.get("reason", "unpaired")
        group = outcomes.setdefault(key, {"trades": 0, "pnl": 0.0})
        group["trades"] += 1
        group["pnl"] += trade["pnl"]
    for trade in [*trades, *positions]:
        fills = trade.get("fills", [])
        if not fills:
            missing += 1
            continue
        entry = sum(f["quantity"] for f in fills if f["leg"] == "entry")
        hedge = sum(f["quantity"] for f in fills if f["leg"] == "hedge")
        exits = sum(f["quantity"] for f in fills if f["leg"] == "exit")
        checked += 1
        if hedge+exits > entry+1e-6:
            errors.append({"market": trade["market"], "issue": "over_reduced_position"})
        if any(f["side"] == trade["side"] for f in fills if f["leg"] == "hedge"):
            errors.append({"market": trade["market"], "issue": "same_side_hedge"})
    return result(checked, errors, missing, realized_outcomes=outcomes,
                  note="Checks quantity and opposite side. A hedge can still fail to execute live.")


def accounting_stage(summary, checkpoint):
    model = {**summary, "cash": checkpoint["cash"], "trade_details": checkpoint["trades"],
             "open_positions": list(checkpoint["positions"].values())}
    audit = reconcile(model)
    return result(audit["checks"], audit["errors"], note=audit["note"])


def run(source, state, stage="all"):
    if stage not in (*STAGES, "all"):
        raise ValueError("Unknown stage")
    uri = lambda p: Path(p).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri(source), uri=True)) as src, \
            closing(sqlite3.connect(uri(state), uri=True)) as shadow:
        src.execute("BEGIN")
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started"}
        data = json.loads(row[0])
        output = {}
        config = None
        if stage in ("all", "signals"):
            from .simulator import Config
            settings = json.loads(src.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
            config = Config(**settings["variants"]["drawdown_control"])
        if stage in ("all", "data"):
            output["data"] = data_stage(src, data["start"], data["watermark"])
        if stage in ("all", "reference"):
            output["reference"] = reference_stage(src, data["start"], data["watermark"])
        for name, cp in data["checkpoints"].items():
            trades, positions = cp["trades"], list(cp["positions"].values())
            checks = {}
            if stage in ("all", "signals"):
                checks["signals"] = signal_stage(trades, positions, src, config)
            if stage in ("all", "execution"):
                checks["execution"] = execution_stage(src, trades, positions)
            if stage in ("all", "hedges"):
                checks["hedges"] = hedge_stage(trades, positions)
            if stage in ("all", "accounting"):
                checks["accounting"] = accounting_stage(data["models"][name], cp)
            if checks:
                output[name] = checks
        return {"watermark": data["watermark"], "stages": output,
                "warning": "Paper checkpoints only. Empty stages are insufficient evidence. No live order validation."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--stage", choices=("all", *STAGES), default="all")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    report = run(a.db, a.state, a.stage)
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
