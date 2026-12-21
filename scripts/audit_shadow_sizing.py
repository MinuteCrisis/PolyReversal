"""Check minimum-size feasibility for existing paper shadow balances."""
import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from polyreversal.controller import drawdown_scale
from polyreversal.payoff_shadow import connect_source, source_config
from polyreversal.sizing import limits

SHADOWS = {
    "daily-budget-shadow": {"control": False, "guarded": False},
    "adaptive-hedge-shadow": {"control": False, "adaptive": True},
    "prearmed-hedge-shadow": {"control": False, "prearmed": True},
    "prearmed-budget-shadow": {"control": False, "prearmed_budget": True},
    "prearmed-sell-stop-shadow": {"control": False, "prearmed_sell_stop": True},
    "payoff-shadow-v1": {"baseline": True, "payoff": True},
    "strategy-forward": {"baseline": True, "payoff": True},
}


def main():
    with closing(connect_source("data/predictor-live.sqlite")) as src:
        config = source_config(src)
    result = {}
    for name, modes in SHADOWS.items():
        path = Path("data")/(name+".sqlite")
        if not path.exists():
            continue
        with closing(connect_source(path)) as db:
            table = "state" if name == "strategy-forward" else "shadow"
            saved = db.execute(f"SELECT payload FROM {table} WHERE id=1").fetchone()
        if not saved:
            continue
        state = json.loads(saved[0])
        models = {}
        for model, scheduled in modes.items():
            cp = state["checkpoints"][model]
            equity = (25+sum(t["pnl"] for t in cp["trades"]) if name == "strategy-forward"
                      else state["models"][model]["ending"])
            peak = cp["peak_equity"]
            scale = (drawdown_scale(equity, peak, config.controller_drawdown, config.controller_min_scale)
                     if config.controller == "drawdown" else 1)
            day = datetime.fromtimestamp(state["watermark"], timezone.utc).date().isoformat()
            risk = limits(config, equity, cp["day_open"].get(day, equity), scale)
            target = max(config.pair_target, .97) if scheduled and config.max_wait >= 180 else config.pair_target
            unit = config.entry+.05*config.entry*(1-config.entry)
            qty = math.floor(100*min(risk.initial/unit, risk.exposure/(target+.025))+1e-9)/100
            models[model] = {"equity": equity, "target_for_sizing": target, "gross_max_shares": qty,
                             "five_share_minimum_possible": qty >= 5}
        result[name] = {"watermark": state["watermark"], "models": models}
    Path("docs/phase2-shadow-sizing-snapshot.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
