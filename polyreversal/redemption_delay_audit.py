"""Check whether paper purchases remain cash-feasible with delayed pair redemption."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def inspect(checkpoint, starting=25, delay=60):
    if delay < 0:
        raise ValueError("Delay must be nonnegative")
    events = []
    missing = 0
    for trade in [*checkpoint.get("trades", []), *checkpoint.get("positions", {}).values()]:
        fills = trade.get("fills")
        if not fills:
            missing += 1
            continue
        sold = 0
        for fill in fills:
            value = fill["notional"]
            fee = fill["fee"]
            if fill.get("action", "buy") == "sell":
                sold += value-fee
                amount = value-fee
            else:
                amount = -value-fee
            events.append((fill["ts"], 1, amount, trade["market"]))
        if "pnl" not in trade:
            continue
        timeline = trade.get("timeline", [])
        if not timeline or timeline[-1]["state"] != "COMPLETED":
            missing += 1
            continue
        payout = trade["pnl"]+trade["first_leg_cost"]+trade["hedge_cost"]-sold
        ts = timeline[-1]["ts"] + (delay if trade.get("completed_pair") else 0)
        events.append((ts, 0, payout, trade["market"]))
    cash = minimum = starting
    violations = []
    for ts, _, amount, market in sorted(events):
        cash += amount
        minimum = min(minimum, cash)
        if cash < -1e-6:
            violations.append({"ts": ts, "market": market, "cash": cash})
    return {"minimum_cash": minimum, "negative_cash_events": violations, "missing_records": missing,
            "cash_feasible": not violations and not missing,
            "scope": "Cash-only counterfactual. Does not enforce reserve, order limits, "
                     "or rerun decisions after an infeasible fill. Same-time payouts precede purchases."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--delay", type=float, default=60)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.state).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        data = json.loads(db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
    result = {name: inspect(cp, data["models"][name]["starting"], a.delay)
              for name, cp in data["checkpoints"].items()}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
