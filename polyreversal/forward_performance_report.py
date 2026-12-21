"""Generate a read-only forward report for a fixed elapsed-day checkpoint."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path


def report(db, days):
    if days not in (1, 3, 7, 14):
        raise ValueError("Choose 1, 3, 7 or 14 days")
    saved = db.execute("SELECT payload FROM state WHERE id=1").fetchone()
    if not saved:
        return {"status": "not_started"}
    state = json.loads(saved[0])
    end = min(state["watermark"], state["start"]+days*86400)
    signals = db.execute("SELECT count(*) FROM signals WHERE ts<=?", (end,)).fetchone()[0]
    models = {}
    for model in ("baseline", "payoff"):
        trades = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM closed WHERE model=? AND ts<=? ORDER BY ts,market", (model, end))]
        events = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM events WHERE model=? AND ts<=? ORDER BY ts,id", (model, end))]
        counts = Counter(e["event"] for e in events)
        wins = [t["pnl"] for t in trades if t["pnl"] > 0]
        losses = [t["pnl"] for t in trades if t["pnl"] < 0]
        balance = peak = 25.
        drawdown = 0.
        for trade in trades:
            balance += trade["pnl"]
            peak = max(peak, balance)
            drawdown = max(drawdown, peak-balance)
        fees = sum(f.get("fee", 0.) for t in trades for f in t.get("fills", []))
        models[model] = {"starting": 25, "settled_balance": balance, "net_profit": balance-25,
            "closed_trades": len(trades), "eligible_signals": signals,
            "net_per_eligible_signal": (balance-25)/signals if signals else None,
            "win_rate": len(wins)/len(trades) if trades else None,
            "average_win": sum(wins)/len(wins) if wins else None,
            "average_loss": sum(losses)/len(losses) if losses else None,
            "profit_factor": sum(wins)/-sum(losses) if losses else None,
            "settled_trade_fees": fees, "max_settled_drawdown": drawdown,
            "execution_event_counts": dict(counts)}
    return {"start": state["start"], "through": end, "days": days,
            "complete": state["watermark"] >= state["start"]+days*86400,
            "signature": state["signature"], "models": models,
            "limitations": "Settled P&L excludes open positions. Event counts include repeated attempts. "
            "The simulator may omit some rejection details. Coverage and independence require separate review."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state", default="data/strategy-forward.sqlite")
    p.add_argument("--days", type=int, choices=(1, 3, 7, 14), required=True)
    p.add_argument("--output")
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.state).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = report(db, a.days)
    output = json.dumps(result, indent=2, allow_nan=False)
    if a.output:
        Path(a.output).write_text(output+"\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
