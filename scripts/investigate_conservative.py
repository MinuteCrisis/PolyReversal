"""Reconcile two frozen prearmed execution scenarios market by market."""
import argparse
import hashlib
import inspect
import json
import math
import textwrap
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import inventory, open_source, select_markets, stream, SCENARIOS
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
import polyreversal.prearmed_hedge_simulator as frozen
from polyreversal.simulator import Config


def instrument():
    src = textwrap.dedent(inspect.getsource(PrearmedHedgeSimulator.run))
    marker = '        if qty < max(s.minimum(side), s.minimum(opposite(side))):'
    assert src.count(marker) == 1
    src = src.replace(marker, marker+'''
            record(ts, s.market, "diagnostic_minimum", quantity=qty,
                   minimum=max(s.minimum(side), s.minimum(opposite(side))), equity=equity_value())''')
    marker = '        if cash-risk.reserve-committed < budget+reserve:'
    assert src.count(marker) == 1
    src = src.replace(marker, marker+'''
            record(ts, s.market, "diagnostic_reserve", cash=cash, committed=committed,
                   required=budget+reserve, cash_floor=risk.reserve)''')
    marker = '        if (s.market in seen or s.end-ts < c.min_remaining or len(positions) >= c.max_positions'
    assert src.count(marker) == 1
    src = src.replace(marker, '''        if any(s.book(side).asks and s.book(side).asks[0].price <= c.entry for side in ("UP", "DOWN")):
            if s.market in seen or s.end-ts < c.min_remaining or len(positions) >= c.max_positions or risk.initial <= 0 or risk.exposure <= 0 or daily[day] <= -risk.daily_loss:
                record(ts, s.market, "diagnostic_gate", seen=s.market in seen,
                       remaining=s.end-ts, positions=len(positions), equity=equity_value(),
                       daily=daily[day], daily_limit=risk.daily_loss)
'''+marker)
    ns = dict(vars(frozen))
    exec(compile(src, "<diagnostic-prearmed>", "exec"), ns)
    return type("DiagnosticPrearmed", (PrearmedHedgeSimulator,), {"run":ns["run"]})


def run(path):
    factory = instrument()
    with closing(open_source(path)) as db:
        selected,_ = select_markets([inventory(db)])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        events = stream(db, set(outcomes), 0)
        cps, audits = {}, {s:defaultdict(dict) for s in ("base","conservative")}
        for hour, group in groupby(events, key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for scenario in audits:
                result = factory(Config(**SCENARIOS[scenario])).run(rows,outcomes,
                    as_of=math.nextafter((hour+1)*3600.,-math.inf),resolution_times=times,
                    checkpoint=cps.get(scenario),save_checkpoint=True,audit=True)
                cps[scenario] = result["checkpoint"]
                for event in result["execution_audit"]:
                    if event["event"] != "risk_or_time_blocked":
                        if event["event"] == "diagnostic_gate":
                            audits[scenario][event["market"]].setdefault(event["event"], event)
                        else:
                            audits[scenario][event["market"]][event["event"]] = event
        portfolios = {}
        for scenario in audits:
            result = factory(Config(**SCENARIOS[scenario])).run([],outcomes,
                as_of=max(times.values())+1000,resolution_times=times,checkpoint=cps[scenario],
                save_checkpoint=True,audit=True)
            for event in result["execution_audit"]:
                audits[scenario][event["market"]][event["event"]] = event
            trades = result["checkpoint"]["trades"]
            portfolios[scenario] = {"ending":result["ending"], "cash":result["cash"],
                "realized":sum(t["pnl"] for t in trades), "open":len(result["open_positions"]),
                "trades":{t["market"]:t for t in trades}}
    ids = sorted(set().union(*(set(p["trades"]) for p in portfolios.values())))
    rows = []
    for mid in ids:
        row = {"market":mid}
        for scenario,p in portfolios.items():
            trade = p["trades"].get(mid)
            row[scenario] = {"trade":trade, "events":audits[scenario].get(mid,{})}
        a,b = (row[s]["trade"] for s in ("base","conservative"))
        row["delta"] = (b["pnl"] if b else 0)-(a["pnl"] if a else 0)
        row["category"] = "both" if a and b else "base_only" if a else "conservative_only"
        rows.append(row)
    return {"source":str(path), "portfolios":{k:{a:v for a,v in p.items() if a!="trades"}
            for k,p in portfolios.items()},"rows":rows,
            "category_delta":{c:sum(r["delta"] for r in rows if r["category"]==c)
                              for c in ("both","base_only","conservative_only")},
            "note":"Absent trades contribute zero realized P&L. Diagnostic gate events may include later "
                   "rejections after a trade. Compare fills and timelines for allocation and execution differences."}


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--output",default="reports/conservative-trade-diff.json")
    a=p.parse_args()
    r=run(a.db)
    Path(a.output).write_text(json.dumps(r,indent=2),encoding="utf-8")
    print(r["portfolios"],r["category_delta"])
