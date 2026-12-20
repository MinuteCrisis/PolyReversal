"""Read-only, per-policy postmortems for all persisted losing paper trades."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from polyreversal.loss_postmortem import run as main_losses
from polyreversal.payoff_forward_audit import WatermarkedHistory, inspect_loss
from polyreversal.shadow_loss_audit import run as shadow_losses
from polyreversal.simulator import Config


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--output", default="reports/research-loss-review.json")
    a = p.parse_args()
    result = {"main": main_losses(a.db)}
    for name, code in (("daily-budget-shadow", "risk_budget_simulator.py"),
                       ("adaptive-hedge-shadow", "adaptive_hedge_simulator.py"),
                       ("prearmed-hedge-shadow", "prearmed_hedge_simulator.py"),
                       ("prearmed-budget-shadow", "prearmed_budget_simulator.py"),
                       ("prearmed-sell-stop-shadow", "prearmed_sell_stop.py")):
        result[name] = shadow_losses(a.db, f"data/{name}.sqlite", code)
    artifact = json.loads(Path("data/payoff-policy-v1.json").read_text(encoding="utf-8"))
    with closing(sqlite3.connect(Path("data/payoff-shadow-v1.sqlite").resolve().as_uri()+"?mode=ro",
                                 uri=True)) as shadow:
        state = json.loads(shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        cache = WatermarkedHistory(state["watermark"])
        config = Config(**artifact["config"])
        models = {name: [inspect_loss(source, trade, config, cache, state["watermark"])
                         for trade in cp["trades"] if trade["pnl"] < 0]
                  for name, cp in state["checkpoints"].items()}
    result["payoff-shadow-v1"] = {"watermark": state["watermark"], "models": models}
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(a.output)


if __name__ == "__main__":
    main()
