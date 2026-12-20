"""Report matched-window $25 paper portfolios for frozen research policies."""
import argparse
import json
import logging
import sqlite3
import time
import tempfile
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator
from .reconcile import reconcile
from .pnl_breakdown import breakdown


def shadow_report_path(db_path, filename):
    return Path(db_path).resolve().parent.parent / "reports" / filename


def write_report(path, report):
    """Publish complete JSON for readers polling during a refresh."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(report, handle, indent=2, allow_nan=False)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run(db_path, sequence_path, entry_path):
    now = time.time()
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        last = db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
        settings = {k: json.loads(v) for k,v in db.execute(
            """SELECT key,value FROM settings WHERE key IN
               ('predictor_status','predictor_heartbeat','bot_report','bot_heartbeat','bot_status')""")}
        if settings.get("bot_report"):
            bot = settings["bot_report"]
            heartbeat = settings.get("bot_heartbeat", 0)
            models = {}
            for name, r in bot["models"].items():
                models[name] = {
                    "accounting": reconcile(r),
                    "pnl_breakdown": breakdown(r),
                    "equity_at_cost": round(r["ending"], 4), "net_pnl": round(r["net_profit"], 4),
                    "realized_pnl": round(sum(t["pnl"] for t in r["trade_details"]), 4),
                    "cash": round(r["cash"], 4), "closed_trades": r["trades"],
                    "open_positions": len(r["open_positions"]),
                    "completed_pair_rate": r["hedge_completion_rate"],
                    "max_drawdown_settled": r["max_drawdown_settled"], "daily": r["daily"]}
            result = {"starting_balance": bot["models"]["baseline"]["starting"], "start": bot["started"],
                      "as_of": bot["updated"], "mode": "paper_simulation", "models": models,
                      "data_health": {"bot_status": settings.get("bot_status"),
                        "heartbeat_age_seconds": round(now-heartbeat, 1),
                        "last_snapshot_age_seconds": round(now-last, 1) if last else None,
                        "stale": now-heartbeat > 60 or last is None or now-last > 60},
                      "note": "Running bot portfolios. Open positions are carried at cost. No real orders."}
            return result
        sequence = json.loads(Path(sequence_path).read_text(encoding="utf-8"))
        entry = json.loads(Path(entry_path).read_text(encoding="utf-8"))
        start = max(sequence["forward_start"], entry["forward_start"])
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts,market", (start, now))]
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
    config = Config(balance=25, max_age=15)
    policies = {"baseline": (config, None),
                "sequence_shadow": (config, sequence),
                "entry_threshold_shadow": (replace(config, **entry["candidate"]), None),
                "adaptive_allocation": (replace(config, allocation_mode="adaptive"), None)}
    result = {"starting_balance": 25, "start": start, "as_of": now, "snapshots": len(rows),
              "mode": "paper_simulation", "models": {},
              "data_health": {"collector_status": settings.get("predictor_status", "unknown"),
                              "last_snapshot_age_seconds": round(now-last, 1) if last else None,
                              "stale": last is None or now-last > 60}}
    for name, (c, model) in policies.items():
        r = Simulator(c, sequence=model).run(rows, outcomes, as_of=now, resolution_times=times)
        result["models"][name] = {
            "accounting": reconcile(r),
            "pnl_breakdown": breakdown(r),
            "equity_at_cost": round(r["ending"], 4), "net_pnl": round(r["net_profit"], 4),
            "realized_pnl": round(sum(t["pnl"] for t in r["trade_details"]), 4),
            "cash": round(r["cash"], 4), "closed_trades": r["trades"],
            "open_positions": len(r["open_positions"]),
            "completed_pair_rate": r["hedge_completion_rate"],
            "max_drawdown_settled": r["max_drawdown_settled"], "daily": r["daily"]}
    result["note"] = "Independent simulated portfolios. Open positions are carried at cost. No real orders."
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--sequence", default="data/frozen-sequence-v1.json")
    p.add_argument("--entry", default="data/frozen-entry-v1.json")
    p.add_argument("--output", default="reports/latest-pnl-25.json")
    p.add_argument("--forward-manifest", default="data/forward-drawdown-v3.json")
    args = p.parse_args()
    report = run(args.db, args.sequence, args.entry)
    if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve():
        for key, filename in (("daily_budget_shadow", "daily-budget-shadow.json"),
                              ("adaptive_hedge_shadow", "adaptive-hedge-shadow.json"),
                              ("prearmed_hedge_shadow", "prearmed-hedge-shadow.json"),
                              ("prearmed_budget_shadow", "prearmed-budget-shadow.json"),
                              ("prearmed_sell_stop_shadow", "prearmed-sell-stop-shadow.json")):
            shadow_path = shadow_report_path(args.db, filename)
            if shadow_path.exists():
                try:
                    report[key] = json.loads(shadow_path.read_text(encoding="utf-8"))
                    state_path = Path(args.db).parent / filename.replace(".json", ".sqlite")
                    if state_path.exists():
                        from .shadow_breakdown import read as shadow_breakdown
                        report[key]["attribution"] = shadow_breakdown(state_path)
                except (OSError, ValueError, KeyError, sqlite3.Error):
                    logging.exception("Shadow report unavailable: %s", key)
        from . import prearmed_forward  # Register the prearmed candidate.
        from . import prearmed_budget_forward
        from . import prearmed_sell_stop_forward
        from .shadow_forward import CANDIDATES, DAY, config_from, gate_hash, identity
        for filename in ("forward-adaptive-hedge-v2.json", "forward-daily-budget-v2.json",
                         "forward-prearmed-hedge-v1.json", "forward-prearmed-budget-v1.json",
                         "forward-prearmed-sell-stop-v1.json"):
            manifest = Path(args.db).parent / filename
            if not manifest.exists():
                continue
            try:
                from contextlib import closing
                item = json.loads(manifest.read_text(encoding="utf-8"))
                with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
                    valid = (item["gate_hash"] == gate_hash() and item["signature"] ==
                             identity(config_from(db), CANDIDATES[item["candidate"]][1]))
                now = time.time()
                status = "invalidated" if not valid else "collecting" if now < item["end"] else "evaluation_due"
                report.setdefault("shadow_forward", {})[item["candidate"]] = {
                    "status": status, "complete_days": max(0, min(item["days"],
                        int((now//DAY*DAY-item["start"])//DAY))), "required_days": item["days"]}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Shadow validation status unavailable: %s", filename)
    manifest_path = Path(args.forward_manifest)
    if manifest_path.exists():
        from .forward_gate import progress
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
                status = progress(db, manifest, time.time())
                if status["status"] == "window_complete":
                    status["next_step"] = "Run polyreversal.forward_gate evaluate for the full replay."
                report["forward_validation"] = status
        except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
            report["forward_validation"] = {"status": "unavailable", "reason": str(exc)}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if report.get("mode") == "paper_simulation" and "start" in report:
        from .loss_postmortem import HistoryCache, run as loss_postmortems
        history_cache = HistoryCache()
        try:
            audit = loss_postmortems(args.db, history_cache)
            target = output.parent / "loss-postmortems.json"
            temporary = target.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
            temporary.replace(target)
        except (OSError, ValueError, KeyError, sqlite3.Error):
            logging.exception("Loss postmortem refresh failed")
        state = Path(args.db).parent / "daily-budget-shadow.sqlite"
        if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve() and state.exists():
            from .shadow_loss_audit import run as shadow_audit
            try:
                audit = shadow_audit(args.db, state, history_cache=history_cache)
                target = output.parent / "shadow-loss-postmortems.json"
                temporary = target.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
                temporary.replace(target)
                report["shadow_loss_summary"] = {"status": audit["status"],
                    "models": {k: {"losses": v["losses"], "loss_pnl": v["loss_pnl"],
                                   "hypotheses": v["hypotheses"]} for k,v in audit["models"].items()}}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Shadow loss postmortem refresh failed")
        adaptive_state = Path(args.db).parent / "adaptive-hedge-shadow.sqlite"
        if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve() and adaptive_state.exists():
            from .shadow_loss_audit import run as shadow_audit
            try:
                audit = shadow_audit(args.db, adaptive_state, "adaptive_hedge_simulator.py", history_cache)
                target = output.parent / "adaptive-loss-postmortems.json"
                temporary = target.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
                temporary.replace(target)
                report["adaptive_loss_summary"] = {"status": audit["status"],
                    "models": {k: {"losses": v["losses"], "loss_pnl": v["loss_pnl"],
                                   "hypotheses": v["hypotheses"]} for k,v in audit["models"].items()}}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Adaptive shadow loss postmortem refresh failed")
        prearmed_state = Path(args.db).parent / "prearmed-hedge-shadow.sqlite"
        if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve() and prearmed_state.exists():
            from .shadow_loss_audit import run as shadow_audit
            try:
                audit = shadow_audit(args.db, prearmed_state, "prearmed_hedge_simulator.py", history_cache)
                target = output.parent / "prearmed-loss-postmortems.json"
                temporary = target.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
                temporary.replace(target)
                report["prearmed_loss_summary"] = {"status": audit["status"],
                    "models": {k: {"losses": v["losses"], "loss_pnl": v["loss_pnl"],
                                   "hypotheses": v["hypotheses"]} for k,v in audit["models"].items()}}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Prearmed shadow loss postmortem refresh failed")
        combined_state = Path(args.db).parent / "prearmed-budget-shadow.sqlite"
        if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve() and combined_state.exists():
            from .shadow_loss_audit import run as shadow_audit
            try:
                audit = shadow_audit(args.db, combined_state, "prearmed_budget_simulator.py", history_cache)
                write_report(output.parent / "prearmed-budget-loss-postmortems.json", audit)
                report["prearmed_budget_loss_summary"] = {"status": audit["status"],
                    "models": {k: {field: v[field] for field in ("losses", "loss_pnl", "hypotheses")}
                               for k,v in audit["models"].items()}}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Combined shadow loss postmortem refresh failed")
        sell_state = Path(args.db).parent / "prearmed-sell-stop-shadow.sqlite"
        if Path(args.db).resolve() == Path("data/predictor-live.sqlite").resolve() and sell_state.exists():
            from .shadow_loss_audit import run as shadow_audit
            try:
                audit = shadow_audit(args.db, sell_state, "prearmed_sell_stop.py", history_cache)
                write_report(output.parent / "prearmed-sell-stop-loss-postmortems.json", audit)
                report["prearmed_sell_stop_loss_summary"] = {"status": audit["status"],
                    "models": {k: {field: v[field] for field in ("losses", "loss_pnl", "hypotheses")}
                               for k,v in audit["models"].items()}}
            except (OSError, ValueError, KeyError, sqlite3.Error):
                logging.exception("Sell-stop shadow loss postmortem refresh failed")
    write_report(output, report)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
