"""Verify recorded paper positions against their entry-time capital limits."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .sizing import limits
from .simulator import Config


def inspect(trades, positions, config=None):
    config = config or Config()
    errors, unknown, observations = [], 0, []
    for p in [*trades, *positions]:
        equity = p.get("entry_equity")
        budget = p.get("initial_budget_limit", p.get("entry_budget"))
        cap = p.get("exposure_limit")
        initial = p.get("first_leg_cost", p.get("cost"))
        hedge = p.get("hedge_cost")
        if any(v is None for v in (equity, budget, cap, initial, hedge)):
            unknown += 1
            continue
        market = p["market"]
        if equity <= 0 or min(budget, cap, initial, hedge) < -1e-6:
            errors.append({"market": market, "reason": "invalid_limits_or_cost"})
            continue
        maximum = limits(config, equity, equity)
        if budget > maximum.initial+1e-6 or cap > maximum.exposure+1e-6:
            errors.append({"market": market, "reason": "limits_exceed_equity_policy"})
        if initial > budget+1e-6:
            errors.append({"market": market, "reason": "initial_budget_exceeded"})
        if initial+hedge > cap+1e-6:
            errors.append({"market": market, "reason": "exposure_limit_exceeded"})
        observations.append({"market": market, "entry_equity": equity,
                             "initial_budget": budget, "initial_cost": initial,
                             "exposure_limit": cap, "total_cost": initial+hedge,
                             "initial_fraction": initial/equity})
    return {"checked": len(observations), "unverifiable": unknown, "errors": errors,
            "positions": observations}


def run(path, source):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started"}
        data = json.loads(row[0])
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
    return {"status": "evaluated", "watermark": data["watermark"],
            "models": {name: inspect(cp["trades"], cp["positions"].values(), config)
                       for name, cp in data["checkpoints"].items()}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--db", default="data/predictor-live.sqlite")
    a = p.parse_args()
    result = run(a.state, a.db)
    print(json.dumps(result, indent=2, allow_nan=False))
    if result["status"] != "evaluated" or any(m["errors"] or m["unverifiable"]
                                                for m in result["models"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
