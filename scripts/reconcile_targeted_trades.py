"""Independently reconcile the targeted closed-trade bridge and risk limits."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from polyreversal.models import fee


def check(diff_path, db_path):
    diff = json.loads(Path(diff_path).read_text(encoding="utf-8"))
    errors, results = [], {}
    def equal(label, a, b):
        if abs(a-b) > 1e-7:
            errors.append({"check":label, "actual":a, "expected":b})
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        outcomes = dict(db.execute("SELECT id,outcome FROM markets"))
        for scenario, portfolio in diff["portfolios"].items():
            net, count, minimum_slack = 0., 0, float("inf")
            for row in diff["rows"]:
                t = row[scenario]["trade"]
                if not t:
                    continue
                count += 1
                market = row["market"]
                fills = t["fills"]
                entry = [f for f in fills if f["leg"] == "entry"]
                hedge = [f for f in fills if f["leg"] == "hedge"]
                if any(f["action"] != "buy" for f in fills):
                    errors.append({"check":"unsupported_sell", "market":market})
                    continue
                for f in fills:
                    raw = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts=? LIMIT 1",
                                     (market, f["ts"])).fetchone()
                    if not raw:
                        errors.append({"check":"missing_fill_snapshot", "market":market, "ts":f["ts"]})
                        continue
                    rate = json.loads(raw[0])["fee_rate"]
                    equal(market+":fee", f["fee"], sum(fee(q, p*q, rate) for p,q in f["levels"]))
                    equal(market+":notional", f["notional"], sum(p*q for p,q in f["levels"]))
                first_cost = sum(f["notional"]+f["fee"] for f in entry)
                hedge_cost = sum(f["notional"]+f["fee"] for f in hedge)
                first_qty = sum(f["quantity"] for f in entry)
                hedge_qty = sum(f["quantity"] for f in hedge)
                equal(market+":first_cost", first_cost, t["first_leg_cost"])
                equal(market+":hedge_cost", hedge_cost, t["hedge_cost"])
                equal(market+":quantity", first_qty, t["first_leg_shares"])
                payout = hedge_qty + (first_qty-hedge_qty if t["side"] == outcomes[market] else 0)
                equal(market+":pnl", payout-first_cost-hedge_cost, t["pnl"])
                slack = t["exposure_limit"]-first_cost-hedge_cost
                minimum_slack = min(minimum_slack, slack)
                if slack < -1e-7 or first_cost > t["initial_budget_limit"]+1e-7 or hedge_qty > first_qty+1e-7:
                    errors.append({"check":"risk_limit", "market":market, "exposure_slack":slack})
                net += t["pnl"]
            equal(scenario+":cash", portfolio["cash"], 25+net)
            equal(scenario+":equity", portfolio["ending"], 25+net)
            results[scenario] = {"trades":count, "net":net, "minimum_exposure_slack":minimum_slack}
    equal("bridge", sum(diff["category_delta"].values()),
          diff["portfolios"]["conservative"]["ending"]-diff["portfolios"]["base"]["ending"])
    return {"passed":not errors, "errors":errors, "portfolios":results}


if __name__ == "__main__":
    result = check("reports/conservative-trade-diff.json", "data/historical-polyorderbooks-15m.sqlite")
    Path("reports/targeted-reconciliation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result)
    if not result["passed"]:
        raise SystemExit(1)
