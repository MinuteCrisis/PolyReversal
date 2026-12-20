from collections import defaultdict
from dataclasses import replace
from .features import score
from .simulator import Simulator, Config


def analyse(rows, outcomes, config=Config()):
    """Label historical opportunities after the fact for descriptive research."""
    markets = defaultdict(list)
    for s in sorted(rows, key=lambda x: x.ts):
        markets[s.market].append(s)
    records = []
    for market, history in markets.items():
        if market not in outcomes:
            continue
        candidate = None
        for i, s in enumerate(history):
            if s.end-s.ts < config.min_remaining:
                continue
            choices = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                       if s.book(side).asks and s.book(side).asks[0].price <= config.entry]
            if choices:
                _, side = min(choices)
                value, _ = score(history[:i+1], side)
                candidate = (s, side, value)
                break
        if not candidate:
            continue
        # Replay the same execution rules with the score gate disabled to label candidates.
        result = Simulator(replace(config, min_score=0)).run(history, {market: outcomes[market]})
        if not result["trade_details"]:
            continue
        trade = result["trade_details"][0]
        states = trade["timeline"]
        filled = next((x["ts"] for x in states if x["state"] == "WAITING_FOR_REVERSAL"), None)
        completed = next((x["ts"] for x in states if x["state"] == "COMPLETED"), None)
        s, side, value = candidate
        records.append({"market": market, "coin": s.coin, "entry_ts": s.ts, "score": value,
                        "completed_pair": trade["completed_pair"], "pnl": trade["pnl"],
                        "hedge_seconds": completed-filled if trade["completed_pair"] and filled is not None else None})

    def summarize(items):
        wins = [x["pnl"] for x in items if x["completed_pair"]]
        losses = [x["pnl"] for x in items if not x["completed_pair"]]
        return {"samples": len(items), "completion_rate": len(wins)/len(items) if items else 0,
                "mean_pnl": sum(x["pnl"] for x in items)/len(items) if items else 0,
                "mean_completed_pnl": sum(wins)/len(wins) if wins else 0,
                "mean_failed_pnl": sum(losses)/len(losses) if losses else 0}

    coins = sorted({x["coin"] for x in records})
    return {"overall": summarize(records),
            "by_coin": {c: summarize([x for x in records if x["coin"] == c]) for c in coins},
            "by_score": {f"{n/10:.1f}–{(n+1)/10:.1f}": summarize(
                [x for x in records if min(9, int(x["score"]*10)) == n]) for n in range(10)},
            "opportunities": records,
            "note": "Descriptive labels use future outcomes. Scores use only the candidate's trailing history. "
                    "Individual market replays omit competition for portfolio capital."}
