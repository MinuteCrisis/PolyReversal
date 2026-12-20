"""Train and evaluate a reversal predictor using resolved, recorded books."""
import argparse
import json
import math
import sqlite3
import time
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path

from .features import indicators, score
from .models import Snapshot, fee, max_buy_price, opposite
from .simulator import Config, Simulator

FEATURES = ("entry_price", "remaining", "spread", "bid_fraction", "ask_depth",
            "heuristic", "price_change", "reference_distance", "reference_missing",
            "hedge_gap", "hedge_depth", "hedge_momentum", "hedge_z",
            "ou_half_life_fraction", "ou_valid", "hedge_volatility",
            "entry_rsi", "entry_band_z", "entry_trend_efficiency",
            "entry_spread_change", "hedge_spread", "hedge_bid_fraction",
            "hedge_depth_ratio", "entry_velocity_10s", "hedge_velocity_10s",
            "hedge_velocity_30s", "hedge_crossings", "reference_velocity",
            "history_fraction", "side_up")


def mean_reversion(samples):
    """Estimate a local OU drift from trailing, irregularly spaced observations."""
    pairs = [(a, b, b[0]-a[0]) for a,b in zip(samples, samples[1:])
             if 0 < b[0]-a[0] <= 10]
    if len(pairs) < 8 or sum(dt for _,_,dt in pairs) < 15:
        return 0.0, 0.0, False
    duration = sum(dt for _,_,dt in pairs)
    mx = sum(a[1]*dt for a,_,dt in pairs)/duration
    my = sum(b[1]-a[1] for a,b,_ in pairs)/duration
    variance = sum(dt*(a[1]-mx)**2 for a,_,dt in pairs)
    if variance < 1e-10:
        return 0.0, 0.0, False
    slope = sum((a[1]-mx)*((b[1]-a[1])-my*dt) for a,b,dt in pairs)/variance
    residual = sum(((b[1]-a[1])-(my+slope*(a[1]-mx))*dt)**2
                   for a,b,dt in pairs)/duration
    if slope >= -1e-6:
        return 0.0, math.sqrt(residual), False
    return math.log(2)/(-slope), math.sqrt(residual), True


def features(history, side, config=Config()):
    s = history[-1]
    book = s.book(side)
    ask = book.asks[0].price
    bid = book.bids[0].price if book.bids else 0
    bids = sum(x.size for x in book.bids[:3])
    asks = sum(x.size for x in book.asks[:3])
    old = next((x.book(side).asks[0].price for x in history
                if x.book(side).asks and x.ts >= s.ts-60), ask)
    ref = (s.underlying/s.opening-1) if s.underlying and s.opening else 0
    if side == "DOWN":
        ref = -ref
    other = s.book(opposite(side))
    target = max_buy_price(config.pair_target-ask-fee(1, ask, s.fee_rate), s.fee_rate)
    hedge = other.asks[0].price if other.asks else 1.0
    hedge_depth = sum(x.size for x in other.asks[:3])
    trail = [(x.ts, x.book(opposite(side)).asks[0].price) for x in history
             if x.ts >= s.ts-60 and x.book(opposite(side)).asks]
    values = [v for _,v in trail]
    average = sum(values)/len(values) if values else hedge
    sd = math.sqrt(sum((v-average)**2 for v in values)/len(values)) if values else 0
    half_life, vol, valid = mean_reversion(trail)
    momentum = hedge-trail[0][1] if trail else 0
    entry_prices = [x.book(side).asks[0].price for x in history
                    if x.ts >= s.ts-60 and x.book(side).asks]
    technical = indicators(entry_prices)
    def past(seconds):
        return next((x for x in history if x.ts >= s.ts-seconds), s)

    def best_ask(x, which):
        levels = x.book(which).asks
        return levels[0].price if levels else None

    def change(which, seconds):
        old_ask, new_ask = best_ask(past(seconds), which), best_ask(s, which)
        return new_ask-old_ask if old_ask is not None and new_ask is not None else 0

    def spread(x, which):
        b = x.book(which)
        return b.asks[0].price-b.bids[0].price if b.asks and b.bids else 1.0

    other_bids = sum(x.size for x in other.bids[:3])
    crossings = sum((a-target)*(b-target) < 0 for a,b in zip(values, values[1:]))
    old_ref = past(30)
    ref_velocity = (s.underlying/old_ref.underlying-1 if s.underlying and old_ref.underlying
                    and s.reference_source == old_ref.reference_source else 0)
    if side == "DOWN":
        ref_velocity = -ref_velocity
    return dict(zip(FEATURES, (ask, (s.end-s.ts)/900, ask-bid,
                bids/(bids+asks) if bids+asks else .5, math.log1p(asks),
                score(history, side)[0], ask-old, ref, float(not (s.underlying and s.opening)),
                hedge-target, math.log1p(hedge_depth), momentum,
                max(-5, min(5, (hedge-average)/sd)) if sd else 0,
                min(5, half_life/max(1, s.end-s.ts)) if valid else 0,
                float(valid), vol, technical["rsi"]/100, technical["z"], technical["trend"],
                spread(s, side)-spread(past(30), side), spread(s, opposite(side)),
                other_bids/(other_bids+hedge_depth) if other_bids+hedge_depth else .5,
                math.log1p(hedge_depth)-math.log1p(asks), change(side, 10),
                change(opposite(side), 10), change(opposite(side), 30), float(crossings),
                ref_velocity, min(1, (s.ts-history[0].ts)/60), float(side == "UP"))))


def opportunities(rows, outcomes, times=None, config=Config(), max_gap=15):
    """One first eligible signal per market. Labels require a continuous post-signal book."""
    times = times or {}
    markets = defaultdict(list)
    for s in rows:
        markets[s.market].append(s)
    records = []
    for market, history in markets.items():
        if market not in outcomes:
            continue
        history.sort(key=lambda s: s.ts)
        for i, s in enumerate(history):
            if s.end-s.ts < config.min_remaining:
                break
            candidates = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                          if s.book(side).asks and s.book(side).asks[0].price <= config.entry]
            if not candidates:
                continue
            _, side = min(candidates)
            tail = history[i:]
            largest_gap = max([s.end-tail[-1].ts]+[b.ts-a.ts for a,b in zip(tail, tail[1:])])
            if largest_gap > max_gap:
                break
            result = Simulator(replace(config, min_score=0)).run(
                tail, {market: outcomes[market]}, as_of=max(s.end+config.settlement_delay,
                times.get(market, 0)), resolution_times=times, audit=True)
            trade = next((t for t in result["trade_details"] if t["timeline"][0]["ts"] == s.ts), None)
            trace = result["execution_audit"]
            later_entry = next((e["ts"] for e in trace
                                if e["event"] == "entry_requested" and e["ts"] > s.ts), None)
            if later_entry is not None:
                trace = [e for e in trace if e["ts"] < later_entry]
            if trade is None:
                reason = "no_executed_trade"
            elif trade["completed_pair"]:
                reason = "profitable_pair" if trade["pnl"] > 0 else "nonprofitable_pair"
            else:
                suffix = "win" if trade["pnl"] > 0 else ("loss" if trade["pnl"] < 0 else "flat")
                prefix = "partial_hedge" if trade["hedge_cost"] > 0 else "unhedged"
                reason = prefix+"_"+suffix
            records.append({"market": market, "coin": s.coin, "start": s.start, "ts": s.ts,
                            "available": max(s.end+config.settlement_delay, times.get(market, 0)),
                            "features": features(history[:i+1], side, config),
                            "filled": trade is not None, "pnl": trade["pnl"] if trade else 0.0,
                            "result": reason, "loss": bool(trade and trade["pnl"] < 0),
                            "largest_post_signal_gap_seconds": largest_gap,
                            "execution_audit": trace,
                            "timeline": trade["timeline"] if trade else [],
                            "first_leg_cost": trade["first_leg_cost"] if trade else 0,
                            "hedge_cost": trade["hedge_cost"] if trade else 0,
                            "success": bool(trade and trade["completed_pair"] and trade["pnl"] > 0)})
            break
    return records


def sigmoid(z):
    return 1/(1+math.exp(-max(-40, min(40, z))))


def fit(rows, penalty=.05, steps=1200):
    if not rows:
        raise ValueError("Training rows required")
    columns = [[r["features"][k] for r in rows] for k in FEATURES]
    means = [sum(c)/len(c) for c in columns]
    scales = [math.sqrt(sum((v-m)**2 for v in c)/len(c)) or 1 for c,m in zip(columns, means)]
    xs = [[(r["features"][k]-m)/s for k,m,s in zip(FEATURES, means, scales)] for r in rows]
    weights, bias = [0.0]*len(FEATURES), 0.0
    for _ in range(steps):
        errors = [sigmoid(bias+sum(w*x for w,x in zip(weights, row)))-int(r["success"])
                  for row,r in zip(xs, rows)]
        grad = [sum(e*x[j] for e,x in zip(errors, xs))/len(xs)+penalty*weights[j]
                for j in range(len(weights))]
        weights = [w-.1*g for w,g in zip(weights, grad)]
        bias -= .1*sum(errors)/len(errors)
    return {"features": list(FEATURES), "means": means, "scales": scales,
            "weights": weights, "bias": bias}


def predict(model, values):
    if model["features"] != list(FEATURES):
        raise ValueError("Feature schema mismatch")
    return sigmoid(model["bias"]+sum(w*(values[k]-m)/s for k,m,s,w in zip(
        FEATURES, model["means"], model["scales"], model["weights"])))


def policy_probability(artifact, values):
    p = predict(artifact["model"], values)
    if artifact.get("loss_model") is not None:
        loss = predict(artifact["loss_model"], values)
        if loss > artifact["max_loss_probability"]:
            return 0.0
    return p


def metrics(rows, probabilities, threshold):
    n = len(rows)
    if not n:
        return {}
    selected = [r for r,p in zip(rows, probabilities) if p >= threshold]
    positives = sum(r["success"] for r in rows)
    hits = sum(r["success"] for r in selected)
    interval = None
    if selected:
        count = len(selected)
        p = hits/count
        z = 1.96
        denom = 1+z*z/count
        center = (p+z*z/(2*count))/denom
        half = z*math.sqrt(p*(1-p)/count+z*z/(4*count*count))/denom
        interval = [max(0, center-half), min(1, center+half)]
    return {"samples": n, "successes": positives, "base_rate": positives/n,
            "brier": sum((p-int(r["success"]))**2 for r,p in zip(rows, probabilities))/n,
            "threshold": threshold, "selected": len(selected), "true_positives": hits,
            "precision": hits/len(selected) if selected else None,
            "recall": hits/positives if positives else None, "precision_wilson_95": interval}


def average_precision(rows, probabilities):
    """Average precision with tied scores processed as a group."""
    from itertools import groupby
    positives = sum(r["success"] for r in rows)
    if not positives:
        return None
    ranked = sorted(zip(probabilities, rows), key=lambda x: x[0], reverse=True)
    seen = hits = 0
    ap = 0.0
    for _, group in groupby(ranked, key=lambda x: x[0]):
        group = list(group)
        new_hits = sum(r["success"] for _,r in group)
        seen += len(group)
        hits += new_hits
        ap += (new_hits/positives)*(hits/seen)
    return ap


def signal_economics(rows, probabilities, threshold):
    """Compare policies on the same signals, including zero-P&L skips and nonfills."""
    selected = [r for r,p in zip(rows, probabilities) if p >= threshold]
    filled = [r for r in selected if r["filled"]]
    pnl = sum(r["pnl"] for r in filled)
    return {"eligible_signals": len(rows), "selected": len(selected),
            "filled": len(filled), "selected_unfilled": len(selected)-len(filled),
            "skipped": len(rows)-len(selected), "net_pnl": pnl,
            "net_pnl_per_eligible_signal": pnl/len(rows) if rows else None,
            "net_pnl_per_filled_trade": pnl/len(filled) if filled else None,
            "profitable_pairs": sum(r["success"] for r in filled),
            "other_trade_pnl": sum(r["pnl"] for r in filled if not r["success"])}


def evaluate(records, cutoffs=None):
    periods = sorted({r["start"] for r in records})
    if len(periods) < 10:
        return {"status": "insufficient_intervals", "intervals": len(periods),
                "required_intervals": 10, "opportunities": len(records)}
    a, b = cutoffs if cutoffs else (periods[int(.6*len(periods))], periods[int(.8*len(periods))])
    train = [r for r in records if r["start"] < a and r["available"] <= a]
    valid = [r for r in records if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in records if r["start"] >= b]
    if any(len(x) < 10 for x in (train, valid, test)) or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_settled_folds", "train": len(train),
                "validation": len(valid), "test": len(test)}
    def brier(rows, probabilities):
        return sum((p-int(r["success"]))**2 for r,p in zip(rows, probabilities))/len(rows)

    models = [(penalty, fit(train, penalty=penalty)) for penalty in (.01, .05, .2, 1.0)]
    penalty, model = min(models, key=lambda pair: brier(
        valid, [predict(pair[1], r["features"]) for r in valid]))
    vp = [predict(model, r["features"]) for r in valid]
    loss_train = [{**r, "success": r["loss"]} for r in train]
    loss_valid = [{**r, "success": r["loss"]} for r in valid]
    loss_models = [(p, fit(loss_train, penalty=p)) for p in (.01, .05, .2, 1.0)]
    loss_penalty, loss_model = min(loss_models, key=lambda pair: brier(
        loss_valid, [predict(pair[1], r["features"]) for r in loss_valid]))
    vl = [predict(loss_model, r["features"]) for r in valid]
    baseline_valid = signal_economics(valid, [1.0]*len(valid), 0)
    valid_rate = sum(r["success"] for r in valid)/len(valid)
    candidates = []
    for loss_cap in (.2, .4, .6, 1.0):
        gated = [p if loss <= loss_cap else 0 for p,loss in zip(vp, vl)]
        for threshold in (.3, .4, .5, .6, .7, .8, .9):
            m = metrics(valid, gated, threshold)
            econ = signal_economics(valid, gated, threshold)
            if (m["selected"] >= 10 and (m["recall"] or 0) >= .2
                    and (m["precision"] or 0) > valid_rate
                    and econ["net_pnl_per_eligible_signal"] > baseline_valid["net_pnl_per_eligible_signal"]):
                m["economics"] = econ
                m["max_loss_probability"] = loss_cap
                candidates.append(m)
    chosen = max(candidates, key=lambda m: (m["economics"]["net_pnl_per_eligible_signal"],
                                            m["precision"])) if candidates else None
    threshold = chosen["threshold"] if chosen else 1.0
    tp = [policy_probability({"model": model, "loss_model": loss_model,
                              "max_loss_probability": chosen["max_loss_probability"] if chosen else 1.0},
                             r["features"]) for r in test]
    base = (sum(r["success"] for r in train)+1)/(len(train)+2)
    return {"status": "evaluated", "train": len(train), "validation": len(valid),
            "threshold_selected": chosen is not None, "validation_metrics": chosen, "penalty": penalty,
            "loss_penalty": loss_penalty, "loss_model": loss_model,
            "test_loss_brier": brier([{**r, "success": r["loss"]} for r in test],
                                    [predict(loss_model, r["features"]) for r in test]),
            "test": metrics(test, tp, threshold),
            "validation_baseline_economics": baseline_valid,
            "test_baseline_economics": signal_economics(test, [1.0]*len(test), 0),
            "test_predictor_economics": signal_economics(test, tp, threshold) if chosen else None,
            "test_average_precision": average_precision(test, tp),
            "test_heuristic_average_precision": average_precision(test, [r["features"]["heuristic"] for r in test]),
            "test_constant_brier": sum((base-int(r["success"]))**2 for r in test)/len(test),
            "model": model, "test_start": b,
            "warning": "Simulated fills; correlated markets and small samples limit inference."}


def walk_forward(records, initial_train=12, validation=6, test_size=6):
    """Refit on settled past labels, then evaluate on disjoint future intervals."""
    if min(initial_train, validation, test_size) < 1:
        raise ValueError("Fold sizes must be positive")
    periods = sorted({r["start"] for r in records})
    folds = []
    for i in range(initial_train+validation, len(periods)-test_size+1, test_size):
        a, b = periods[i-validation], periods[i]
        stop = periods[i+test_size] if i+test_size < len(periods) else float("inf")
        subset = [r for r in records if r["start"] < stop]
        result = evaluate(subset, cutoffs=(a, b))
        fold = {"validation_start": a, "test_start": b, "status": result["status"]}
        if result["status"] == "evaluated":
            for key in ("train", "validation", "threshold_selected", "validation_metrics",
                        "test", "test_baseline_economics", "test_predictor_economics",
                        "test_average_precision", "test_heuristic_average_precision",
                        "test_loss_brier"):
                fold[key] = result[key]
        folds.append(fold)
    return {"status": "evaluated" if folds else "insufficient_intervals",
            "intervals": len(periods), "folds": folds,
            "note": "Each test block is evaluated once. Later folds may train on earlier settled outcomes."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--output")
    p.add_argument("--model-output", help="Write an experimental model if validation selected a threshold")
    p.add_argument("--audit-output", help="Write one JSON record per eligible simulated signal")
    p.add_argument("--walk-forward", action="store_true", help="Evaluate successive chronological blocks")
    p.add_argument("--train-intervals", type=int, default=12)
    p.add_argument("--validation-intervals", type=int, default=6)
    p.add_argument("--test-intervals", type=int, default=6)
    p.add_argument("--max-gap", type=float, default=15,
                   help="Maximum post-signal book gap in seconds")
    p.add_argument("--execution-max-age", type=float, default=15,
                   help="Maximum delay after an order is due before cancellation")
    args = p.parse_args()
    if args.max_gap <= 0 or args.execution_max_age <= 0:
        p.error("Gap and execution age must be positive")
    if min(args.train_intervals, args.validation_intervals, args.test_intervals) < 1:
        p.error("Fold sizes must be positive")
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        config = replace(Config(), max_age=args.execution_max_age)
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        records = []
        for market, outcome in outcomes.items():
            rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            records.extend(opportunities(rows, {market: outcome}, times, config, max_gap=args.max_gap))
    result = evaluate(records)
    if args.walk_forward:
        result["walk_forward"] = walk_forward(records, args.train_intervals,
                                               args.validation_intervals, args.test_intervals)
    if args.audit_output:
        with Path(args.audit_output).open("w", encoding="utf-8") as f:
            for record in sorted(records, key=lambda r: (r["ts"], r["market"])):
                f.write(json.dumps(record, allow_nan=False)+"\n")
    result["audit_results"] = dict((reason, sum(r["result"] == reason for r in records))
                                   for reason in sorted({r["result"] for r in records}))
    result["max_gap_seconds"] = args.max_gap
    result["execution_max_age_seconds"] = args.execution_max_age
    result["label"] = "Profitable completed pair after first eligible signal, with simulated latency and fees."
    if args.model_output:
        if Path(args.model_output).exists():
            result["model_export"] = "Existing frozen model preserved."
        elif result.get("threshold_selected"):
            frozen_at = time.time()
            artifact = {"model": result["model"], "threshold": result["validation_metrics"]["threshold"],
                        "loss_model": result["loss_model"],
                        "max_loss_probability": result["validation_metrics"]["max_loss_probability"],
                        "config": asdict(config), "test_start": result["test_start"],
                        "frozen_at": frozen_at, "forward_start": (int(frozen_at)//900+1)*900}
            # Preserve the first frozen model for genuinely forward evaluation.
            with Path(args.model_output).open("x", encoding="utf-8") as f:
                json.dump(artifact, f, indent=2)
        else:
            result["model_export"] = "Skipped because validation did not select a threshold."
    data = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        Path(args.output).write_text(data, encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
