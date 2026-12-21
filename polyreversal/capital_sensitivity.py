"""Read-only historical capital sensitivity with unchanged percentage risk controls."""
import argparse
import heapq
import json
import math
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .continuous_history import inventory, open_source, select_markets, stream
from .controller import drawdown_scale
from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot, fee
from .prearmed_hedge_simulator import PrearmedHedgeSimulator, scheduled_target
from .simulator import Config
from .sizing import limits


def structural_bound(config, equity, peak, price, rate, minimum):
    scale = (drawdown_scale(equity, peak, config.controller_drawdown, config.controller_min_scale)
             if config.controller == "drawdown" else 1.)
    risk = limits(config, equity, equity, scale)
    target = scheduled_target(config.pair_target, config.max_wait)
    qty = math.floor(100*min(risk.initial/(price+fee(1, price, rate)),
                             risk.exposure/(target+rate/2))+1e-9)/100
    return qty < minimum


def run(path, artifact):
    a = json.loads(Path(artifact).read_text(encoding="utf-8"))
    base = Config(**a["config"])
    if base.balance != 25:
        raise ValueError("Expected frozen $25 configuration")
    configs = {b: replace(base, balance=b) for b in (25, 50, 100, 250)}
    checkpoints = {b: None for b in configs}
    audit_states = {b: None for b in configs}
    reasons = {b: defaultdict(set) for b in configs}
    filled = {b: set() for b in configs}
    signals = {}
    with closing(open_source(path)) as db:
        selected, conflicts = select_markets([inventory(db)])
        if not selected:
            raise ValueError("No resolved markets")
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        events = stream(db, set(outcomes), 0)
        for hour, group in groupby(events, lambda r: int(r[0]//3600)):
            rows = []
            for ts, market, _, raw in group:
                try:
                    s = Snapshot.parse(json.loads(raw))
                except (ValueError, KeyError, TypeError):
                    continue
                rows.append(s)
                if s.end-ts >= base.min_remaining:
                    sides = [k for k in ("UP","DOWN") if s.book(k).asks and s.book(k).asks[0].price <= base.entry]
                    if sides and market not in signals:
                        signals[market] = (ts, s.fee_rate, max(s.min_up, s.min_down))
            boundary = math.nextafter((hour+1)*3600., -math.inf)
            for balance, config in configs.items():
                main = PrearmedHedgeSimulator(config).run(rows, outcomes, as_of=boundary,
                    resolution_times=times, checkpoint=checkpoints[balance], save_checkpoint=True)
                checkpoints[balance] = main["checkpoint"]
                audit = DelayedMergeSimulator(config).run(rows, outcomes, as_of=boundary,
                    resolution_times=times, checkpoint=audit_states[balance], save_checkpoint=True, audit=True)
                audit_states[balance] = audit["checkpoint"]
                for e in audit["execution_audit"]:
                    if e["event"] == "candidate_blocked":
                        reasons[balance][e["market"]].add(e["reason"])
                    elif e["event"] in ("below_minimum_size","reserve_blocked","exposure_limit_rejected","cash_limit_rejected"):
                        reasons[balance][e["market"]].add(e["event"])
                    elif e["event"] == "entry_fill":
                        filled[balance].add(e["market"])
        finish = max(max(x[5] for x in selected)+base.settlement_delay, max(times.values()))+1
        output = {}
        for balance, config in configs.items():
            main = PrearmedHedgeSimulator(config).run([], outcomes, as_of=finish, resolution_times=times,
                       checkpoint=checkpoints[balance], save_checkpoint=True)
            audit = DelayedMergeSimulator(config).run([], outcomes, as_of=finish, resolution_times=times,
                       checkpoint=audit_states[balance], save_checkpoint=True, audit=True)
            trades = main["trade_details"]
            parity = (abs(main["net_profit"]-audit["net_profit"]) < 1e-7 and main["trades"] == audit["trades"])
            closes = sorted((next((x["ts"] for x in reversed(t["timeline"]) if x["state"] == "COMPLETED"), finish),
                             t["pnl"]) for t in trades)
            equity = peak = float(balance)
            i = lockouts = 0
            for market,(ts,rate,minimum) in sorted(signals.items(), key=lambda x:x[1][0]):
                while i < len(closes) and closes[i][0] <= ts:
                    equity += closes[i][1]
                    peak = max(peak, equity)
                    i += 1
                lockouts += structural_bound(config, equity, peak, config.entry, rate, minimum)
            rejected = {m:r for m,r in reasons[balance].items() if m in signals and m not in filled[balance]}
            min_reject = sum(any("minimum" in r for r in rs) for rs in rejected.values())
            risk_reject = sum(any(not ("minimum" in r) for r in rs) for rs in rejected.values())
            output[str(balance)] = {"starting": balance, "ending": main["ending"], "net_pnl": main["net_profit"],
                "net_return_pct": 100*main["net_profit"]/balance, "max_drawdown": main["max_drawdown_settled"],
                "completed_trades": main["trades"], "filled_entry_markets": len(filled[balance]) if parity else None,
                "eligible_markets": len(signals), "minimum_rejected_markets": min_reject if parity else None,
                "risk_rejected_markets": risk_reject if parity else None,
                "structurally_locked_signals": lockouts, "capital_lockout_frequency": lockouts/len(signals) if signals else None,
                "audit_replay_parity": parity, "rejections_may_overlap": True}
    return {"source": str(path), "conflicting_markets": conflicts, "results": output,
        "note": "Exploratory continuous replay. Only initial balance changes. Lockout is the fraction of first eligible markets "
                "where the equity/controller sizing bound is below the market minimum, excluding position reservations. "
                "Rejection categories can overlap. The audited replay must match the frozen prearmed replay."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    p.add_argument("--output", default="reports/capital-sensitivity.json")
    a = p.parse_args()
    result = run(a.db, a.artifact)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
