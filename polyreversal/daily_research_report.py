"""Read-only daily paper performance and data-quality report."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .quality import audit


def connect(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=10)


def closed_on_day(trades, start, end):
    selected = []
    for trade in trades:
        ts = next((x["ts"] for x in reversed(trade.get("timeline", []))
                   if x["state"] == "COMPLETED"), None)
        if ts is not None and start <= ts < end:
            selected.append(trade)
    pnls = [t["pnl"] for t in selected]
    return {"closed": len(pnls), "pairs": sum(bool(t.get("completed_pair")) for t in selected),
            "wins": sum(p > 0 for p in pnls), "losses": sum(p < 0 for p in pnls),
            "realized_net_pnl": sum(pnls), "largest_loss": min(pnls) if any(p < 0 for p in pnls) else None}


def build(source, shadows, day):
    start = datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
    end = start+86400
    with closing(connect(source)) as db:
        db.execute("BEGIN")
        settings = {k: json.loads(v) for k, v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_heartbeat','bot_status')")}
        latest = db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
        quality = audit(db, start, end)
        models = {name: {"starting": m["starting"], "cost_basis_equity": m["ending"],
                        "open_positions": len(m.get("open_positions", [])),
                        **closed_on_day(m.get("trade_details", []), start, end)}
                  for name, m in settings["bot_report"]["models"].items()}
    results = {"main": {"start": settings["bot_report"].get("started"),
                        "watermark": settings["bot_report"].get("updated"), "models": models}}
    for name, path in shadows.items():
        try:
            with closing(connect(path)) as db:
                row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
                state = json.loads(row[0]) if row else {}
            results[name] = {"start": state.get("start"), "watermark": state.get("watermark"), "models": {
                policy: {"starting": 25, "cost_basis_equity": state["models"][policy]["ending"],
                         "open_positions": len(cp.get("positions", {})),
                         **closed_on_day(cp.get("trades", []), start, end)}
                for policy, cp in state.get("checkpoints", {}).items()}}
        except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
            results[name] = {"error": str(exc)}
    for result in results.values():
        watermark = result.get("watermark")
        began = result.get("start")
        result["day_complete"] = (isinstance(watermark, (int, float)) and watermark >= end
                                  and isinstance(began, (int, float)) and began <= start)
    return {"utc_day": day, "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": "paper_only", "latest_snapshot": latest,
            "bot_heartbeat": settings.get("bot_heartbeat"), "bot_status": settings.get("bot_status"),
            "quality": quality, "portfolios": results,
            "note": "Equity is cumulative at each watermark. P&L and counts are for the UTC day. "
                    "Coverage assumes continuous listings and a five-second maximum hold."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--day", default=(datetime.now(timezone.utc)-timedelta(days=1)).date().isoformat())
    p.add_argument("--output-dir", default="reports/daily")
    a = p.parse_args()
    shadows = {n: f"data/{n}.sqlite" for n in ("daily-budget-shadow", "adaptive-hedge-shadow",
               "prearmed-hedge-shadow", "prearmed-budget-shadow", "prearmed-sell-stop-shadow",
               "payoff-shadow-v1")}
    report = build(a.db, shadows, a.day)
    out = Path(a.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{a.day}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(target)
    print(target)


if __name__ == "__main__":
    main()
