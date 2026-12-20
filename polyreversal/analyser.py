from collections import defaultdict
from dataclasses import replace
from .features import score
from .simulator import Simulator, Config
from math import log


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
        records.append({"market": market, "coin": s.coin, "start": s.start, "end": s.end,
                        "entry_ts": s.ts, "score": value,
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


def evaluate_scores(rows, outcomes, config=Config(), resolution_times=None):
    """Evaluate hedge completion scores on chronologically held-out markets."""
    opportunities = analyse(rows, outcomes, config)["opportunities"]
    return evaluate_records(opportunities, config, resolution_times)


def evaluate_store_scores(store, config=Config()):
    records = []
    for rows, outcomes in store.iter_resolved_markets():
        records.extend(analyse(rows, outcomes, config)["opportunities"])
    return evaluate_records(records, config, store.resolution_times())


def evaluate_records(opportunities, config=Config(), resolution_times=None):
    starts = {x["market"]: x["start"] for x in opportunities}
    ends = {x["market"]: x["end"] for x in opportunities}
    resolution_times = resolution_times or {}
    def available(x, cutoff):
        market = x["market"]
        return max(ends[market]+config.settlement_delay, resolution_times.get(market, 0)) <= cutoff
    periods = sorted({starts[x["market"]] for x in opportunities})
    if len(periods) < 5:
        return {"status": "insufficient_intervals", "intervals": len(periods),
                "opportunities": len(opportunities), "required_intervals": 5}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    train = [x for x in opportunities if starts[x["market"]] < a and available(x, a)]
    valid = [x for x in opportunities if a <= starts[x["market"]] < b and available(x, b)]
    test = [x for x in opportunities if starts[x["market"]] >= b]
    if not train or not valid or not test:
        return {"status": "insufficient_settled_folds", "train": len(train),
                "validation": len(valid), "test": len(test)}
    base = (sum(x["completed_pair"] for x in train)+1)/(len(train)+2)
    bins = defaultdict(list)
    for x in train:
        bins[min(9, int(x["score"]*10))].append(x["completed_pair"])

    def predict(x, strength):
        values = bins[min(9, int(x["score"]*10))]
        return (sum(values)+strength*base)/(len(values)+strength)

    def brier(items, fn):
        return sum((fn(x)-int(x["completed_pair"]))**2 for x in items)/len(items) if items else None

    strength = min((2, 10, 30), key=lambda n: brier(valid, lambda x: predict(x, n)))
    def log_loss(x):
        p = min(1-1e-6, max(1e-6, predict(x, strength)))
        return -(int(x["completed_pair"])*log(p)+(1-int(x["completed_pair"]))*log(1-p))
    return {"status": "evaluated", "train": len(train), "validation": len(valid), "test": len(test),
            "shrinkage": strength, "test_completion_rate": sum(x["completed_pair"] for x in test)/len(test),
            "test_brier_raw": brier(test, lambda x: x["score"]),
            "test_brier_calibrated": brier(test, lambda x: predict(x, strength)),
            "test_brier_base_rate": brier(test, lambda x: base),
            "test_log_loss_calibrated": sum(map(log_loss, test))/len(test),
            "warning": "Lower Brier score is better. Labels assume simulated fills and isolated markets."}
