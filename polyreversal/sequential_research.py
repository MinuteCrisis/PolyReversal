"""Causal, market-grouped research for waiting for a better reversal entry."""
import argparse
import json
import math
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from statistics import NormalDist

from .models import Snapshot, fee, max_buy_price, opposite
from .predictor import FEATURES, features, opportunities, sigmoid
from .reversal_labels import quote_reversal
from .simulator import Config


EXTRA = ("side_change_30", "side_change_90", "hedge_change_90", "side_range_90",
         "hedge_range_90", "side_path_efficiency", "hedge_path_efficiency",
         "reference_change_60", "reference_range_60", "seconds_since_low",
         "seconds_since_first_entry", "side_rebound", "hedge_retrace",
         "reference_z_remaining", "reference_drift_z", "reference_realized_vol",
         "reference_crossings", "reference_available", "first_passage_probability")
CROSS = ("other_return_15", "other_return_60", "other_breadth_30", "other_dispersion_30",
         "btc_return_30", "cross_available")
SCHEMA = FEATURES + EXTRA + CROSS
BOOK_KEYS = ("entry_price", "remaining", "spread", "bid_fraction", "ask_depth",
             "hedge_gap", "hedge_depth", "hedge_momentum", "hedge_z",
             "hedge_volatility", "hedge_spread", "hedge_bid_fraction",
             "side_change_30", "hedge_change_90", "side_path_efficiency",
             "side_rebound", "seconds_since_first_entry")
REFERENCE_KEYS = BOOK_KEYS + ("reference_distance", "reference_available",
    "reference_z_remaining", "reference_drift_z", "reference_realized_vol",
    "reference_crossings", "first_passage_probability", "z_absolute", "z_drift", "gap_time")
FAMILIES = {"passage": ("first_passage_probability", "reference_available", "remaining",
                         "hedge_gap", "spread"),
            "book": BOOK_KEYS, "reference": REFERENCE_KEYS,
            "cross": REFERENCE_KEYS + CROSS, "all": SCHEMA}


def value(features, key):
    if key == "z_absolute":
        return abs(features["reference_z_remaining"])
    if key == "z_drift":
        return max(-10, min(10, features["reference_z_remaining"] + features["reference_drift_z"]))
    if key == "gap_time":
        return features["hedge_gap"]/math.sqrt(max(.01, features["remaining"]))
    return features.get(key, 0.0) if key in CROSS else features[key]


class ReferenceIndex:
    """As-of reference observations from other assets, never future ticks."""
    def __init__(self, rows):
        grouped = defaultdict(list)
        for coin, ts, price, source in rows:
            if price and price > 0:
                grouped[coin].append((ts, price, source))
        self.series = {}
        for coin, values in grouped.items():
            values.sort(key=lambda x: x[0])
            self.series[coin] = ([x[0] for x in values], values)

    def change(self, coin, ts, seconds):
        if coin not in self.series:
            return None
        times, values = self.series[coin]
        i, j = bisect_right(times, ts)-1, bisect_right(times, ts-seconds)-1
        if j < 0 or i < 0 or ts-times[i] > 15 or ts-seconds-times[j] > 15:
            return None
        if values[i][2] != values[j][2]:
            return None
        return math.log(values[i][1]/values[j][1])

    def features(self, coin, ts, side):
        sign = 1 if side == "UP" else -1
        def changes(window):
            return [sign*x for other in self.series if other != coin
                    and (x := self.change(other, ts, window)) is not None]
        short, long, medium = changes(15), changes(60), changes(30)
        avg = lambda xs: sum(xs)/len(xs) if xs else 0
        btc = self.change("BTC", ts, 30) if coin != "BTC" else None
        mean = avg(medium)
        return dict(zip(CROSS, (avg(short), avg(long), avg([1 if x > 0 else -1 if x < 0 else 0
                    for x in medium]), math.sqrt(avg([(x-mean)**2 for x in medium])),
                    sign*btc if btc is not None else 0, float(bool(medium)))))


def passage_probability(distance, drift):
    """Brownian upper-barrier hit probability over unit time and variance."""
    if distance <= 0:
        return 1.0
    drift = max(-2, min(2, drift))
    cdf = lambda x: .5*math.erfc(-x/math.sqrt(2))
    p = cdf(drift-distance) + math.exp(max(-40, min(40, 2*drift*distance)))*cdf(-drift-distance)
    return max(0, min(1, p))


def sequential_features(history, side, first_ts, config):
    """All windows end at the decision timestamp."""
    current = history[-1]
    out = features(history, side, config)
    trail = [s for s in history if s.ts >= current.ts-90
             and s.book(side).asks and s.book(opposite(side)).asks]
    if not trail:
        trail = [current]
    a = [s.book(side).asks[0].price for s in trail]
    b = [s.book(opposite(side)).asks[0].price for s in trail]
    def delta(values, seconds):
        old = next((i for i,s in enumerate(trail) if s.ts >= current.ts-seconds), len(trail)-1)
        return values[-1]-values[old]
    def efficiency(values):
        path = sum(abs(y-x) for x,y in zip(values, values[1:]))
        return abs(values[-1]-values[0])/path if path else 0
    refs = [(s.ts, s.underlying) for s in trail if s.underlying is not None
            and s.reference_source == current.reference_source]
    ref60 = [(t,p) for t,p in refs if t >= current.ts-60]
    ref_change = (ref60[-1][1]/ref60[0][1]-1) if ref60 else 0
    if side == "DOWN":
        ref_change = -ref_change
    ref_range = (max(p for _,p in ref60)/min(p for _,p in ref60)-1) if ref60 else 0
    ref_history = [s for s in history if s.ts >= current.ts-180 and s.underlying
                   and s.reference_source == current.reference_source]
    moves = [(math.log(y.underlying/x.underlying), y.ts-x.ts)
             for x,y in zip(ref_history, ref_history[1:]) if 0 < y.ts-x.ts <= 15]
    duration = sum(dt for _,dt in moves)
    vol = math.sqrt(sum(dx*dx for dx,_ in moves)/duration) if duration else 0
    sign = 1 if side == "UP" else -1
    has_ref = bool(current.underlying and current.opening and vol > 1e-10)
    scale = vol*math.sqrt(max(1, current.end-current.ts)) if has_ref else 1
    z = sign*math.log(current.underlying/current.opening)/scale if has_ref else 0
    drift = sign*sum(dx for dx,_ in moves)/duration if duration else 0
    drift_z = drift*(current.end-current.ts)/scale if has_ref else 0
    distances = [s.underlying/s.opening-1 for s in ref_history if s.opening]
    ref_crossings = sum(x*y < 0 for x,y in zip(distances, distances[1:]))
    passage = .5
    if has_ref:
        remaining = current.end-current.ts
        horizon = min(config.max_wait, remaining)
        sigma = vol*math.sqrt(max(1, horizon))
        entry = current.book(side).asks[0].price
        hedge_limit = max_buy_price(config.pair_target-entry-fee(1, entry, current.fee_rate),
                                    current.fee_rate)
        # Approximate the binary price barrier with a normal terminal probability.
        barrier_z = NormalDist().inv_cdf(max(.001, min(.999, 1-hedge_limit)))
        barrier = barrier_z*vol*math.sqrt(max(1, remaining-horizon/2))
        signed_log_distance = sign*math.log(current.underlying/current.opening)
        distance = (barrier-signed_log_distance)/sigma
        passage = passage_probability(distance, .25*drift*horizon/sigma)
    low_index = min(range(len(a)), key=lambda i: a[i])
    out.update(zip(EXTRA, (delta(a, 30), delta(a, 90), delta(b, 90),
               max(a)-min(a), max(b)-min(b), efficiency(a), efficiency(b),
               ref_change, ref_range, (current.ts-trail[low_index].ts)/90,
               (current.ts-first_ts)/900, a[-1]-min(a), max(b)-b[-1],
               max(-10, min(10, z)), max(-10, min(10, drift_z)), vol,
               float(ref_crossings), float(has_ref), passage)))
    return out


def candidates(history, outcome, available, config=Config(), max_gap=120, stride=30, cross=None):
    """One decision per time bucket. Labels use the same execution simulator."""
    if stride <= 0:
        raise ValueError("stride must be positive")
    history = sorted(history, key=lambda s: s.ts)
    eligible = next((i for i,s in enumerate(history) if s.end-s.ts >= config.min_remaining
                     and any(s.book(side).asks and s.book(side).asks[0].price <= config.entry
                             for side in ("UP", "DOWN"))), None)
    if eligible is None:
        return []
    # Exclude incomplete markets as a unit. Otherwise a missing early label
    # could incorrectly make a later decision appear to be the first choice.
    tail = history[eligible:]
    if max([tail[-1].end-tail[-1].ts]+[b.ts-a.ts for a,b in zip(tail, tail[1:])]) > max_gap:
        return []
    used = set()
    first_ts = None
    rows = []
    for i,s in enumerate(history):
        if s.end-s.ts < config.min_remaining:
            break
        choices = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                   if s.book(side).asks and s.book(side).asks[0].price <= config.entry]
        if not choices:
            continue
        if first_ts is None:
            first_ts = s.ts
        bucket = int((s.ts-s.start)//stride)
        if bucket in used:
            continue
        used.add(bucket)
        # A future outcome is used only to label the candidate, never as a feature.
        labeled = opportunities(history[i:], {s.market: outcome}, {s.market: available},
                                config, max_gap=max_gap)
        if not labeled:
            continue
        row = labeled[0]
        side = min(choices)[1]
        row["features"] = sequential_features(history[:i+1], side, first_ts, config)
        row["features"].update(cross.features(s.coin, s.ts, side) if cross else dict.fromkeys(CROSS, 0.0))
        hit, seconds = quote_reversal(history, i, side, config)
        row["quote_reversal"] = hit
        row["seconds_to_quote_reversal"] = seconds
        rows.append(row)
    return rows


def decision(history, side, artifact, config, cross=None):
    """Evaluate only the first eligible observation in each time bucket."""
    current = history[-1]
    settings = artifact["settings"]
    stride = settings["stride"]
    eligible = [s for s in history if s.end-s.ts >= config.min_remaining
                and any(s.book(k).asks and s.book(k).asks[0].price <= config.entry
                        for k in ("UP", "DOWN"))]
    if not eligible:
        return None
    bucket = int((current.ts-current.start)//stride)
    if any(int((s.ts-s.start)//stride) == bucket for s in eligible[:-1]):
        return None
    values = sequential_features(history, side, eligible[0].ts, config)
    values.update(cross.features(current.coin, current.ts, side) if cross else dict.fromkeys(CROSS, 0.0))
    return probability(artifact["model"], values)


def fit_grouped(rows, penalty=.2, steps=500, keys=SCHEMA):
    if not rows:
        raise ValueError("Training rows required")
    counts = defaultdict(int)
    for r in rows:
        counts[r["market"]] += 1
    weights = [1/counts[r["market"]] for r in rows]
    total = sum(weights)
    means = [sum(w*value(r["features"], k) for w,r in zip(weights, rows))/total for k in keys]
    scales = [math.sqrt(sum(w*(value(r["features"], k)-m)**2 for w,r in zip(weights, rows))/total) or 1
              for k,m in zip(keys, means)]
    xs = [[(value(r["features"], k)-m)/d for k,m,d in zip(keys, means, scales)] for r in rows]
    coef, bias = [0.0]*len(keys), 0.0
    for _ in range(steps):
        errors = [w*(sigmoid(bias+sum(a*b for a,b in zip(coef, x)))-int(r["success"]))
                  for w,x,r in zip(weights, xs, rows)]
        grad = [sum(e*x[j] for e,x in zip(errors, xs))/total+penalty*coef[j]
                for j in range(len(coef))]
        coef = [a-.05*g for a,g in zip(coef, grad)]
        bias -= .05*sum(errors)/total
    return {"schema": list(keys), "means": means, "scales": scales,
            "weights": coef, "bias": bias}


def probability(model, values):
    if model.get("kind") == "hist_ev":
        from .tree_export import predict_hist_raw
        keys = model["schema"]
        if tuple(keys) not in FAMILIES.values():
            raise ValueError("Feature schema mismatch")
        return predict_hist_raw(model["ensemble"], [value(values, k) for k in keys])
    if tuple(model["schema"]) not in FAMILIES.values():
        raise ValueError("Feature schema mismatch")
    return sigmoid(model["bias"]+sum(w*(value(values, k)-m)/d for k,m,d,w in zip(
        model["schema"], model["means"], model["scales"], model["weights"])))


def select(rows, probabilities, threshold):
    """Select the first qualifying decision per market, in chronological order."""
    chosen = {}
    for r,p in sorted(zip(rows, probabilities), key=lambda pair: pair[0]["ts"]):
        if p >= threshold and r["market"] not in chosen:
            chosen[r["market"]] = r
    return list(chosen.values())


def outcomes(rows, chosen):
    markets = len({r["market"] for r in rows})
    n = len(chosen)
    hits = sum(r["success"] for r in chosen)
    pnl = sum(r["pnl"] for r in chosen)
    return {"eligible_markets": markets, "selected": n, "successes": hits,
            "precision": hits/n if n else None, "coverage": n/markets if markets else 0,
            "net_pnl_per_eligible_market": pnl/markets if markets else None}


def evaluate(rows, train_intervals=40, validation_intervals=20, test_intervals=16):
    periods = sorted({r["start"] for r in rows})
    folds = []
    for i in range(train_intervals+validation_intervals, len(periods)-test_intervals+1, test_intervals):
        a, b = periods[i-validation_intervals], periods[i]
        end = periods[i+test_intervals] if i+test_intervals < len(periods) else float("inf")
        train = [r for r in rows if r["start"] < a and r["available"] <= a]
        valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
        test = [r for r in rows if b <= r["start"] < end]
        if min(len({r["market"] for r in x}) for x in (train, valid, test)) < 5:
            continue
        if len({r["success"] for r in train}) < 2:
            continue
        baseline = outcomes(valid, select(valid, [1]*len(valid), 0))
        choices = []
        for penalty in (.05, .2, 1.0):
            model = fit_grouped(train, penalty)
            probs = [probability(model, r["features"]) for r in valid]
            for threshold in (.2, .3, .4, .5, .6, .7, .8):
                result = outcomes(valid, select(valid, probs, threshold))
                if result["selected"] >= 5 and result["coverage"] >= .5 and (
                    result["precision"] > baseline["precision"] and
                    result["net_pnl_per_eligible_market"] >= baseline["net_pnl_per_eligible_market"]):
                    choices.append((result["precision"], result["coverage"], threshold, model, result))
        fold = {"test_start": b, "baseline": outcomes(test, select(test, [1]*len(test), 0)),
                "selected_policy": bool(choices)}
        if choices:
            _, _, threshold, model, validation = max(choices, key=lambda x: (x[0], x[1]))
            selected = select(test, [probability(model, r["features"]) for r in test], threshold)
            fold.update(threshold=threshold, validation=validation, test=outcomes(test, selected))
        folds.append(fold)
    return {"folds": folds, "candidate_rows": len(rows),
            "warning": "Exploratory correlated samples. Test blocks are chronological. Simulated execution only."}


def load_candidates(path, config, max_gap, stride, cross_asset=False, start=None):
    rows = []
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        cross = None
        if cross_asset:
            query = "SELECT json_extract(payload,'$.coin'),ts,payload FROM snapshots"
            params = ()
            if start is not None:
                query += " WHERE ts>=?"
                params = (start-75,)
            cross = ReferenceIndex((coin, ts, data.get("underlying"), data.get("reference_source"))
                for coin, ts, payload in db.execute(query, params)
                for data in [json.loads(payload)])
        query = "SELECT id,outcome,resolved_at FROM markets WHERE outcome IS NOT NULL"
        params = ()
        if start is not None:
            query += " AND id IN (SELECT market FROM snapshots WHERE ts>=?)"
            params = (start,)
        for market, outcome, available in db.execute(query, params):
            history = [Snapshot.parse(json.loads(payload)) for (payload,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if history and (start is None or history[0].start >= start):
                rows.extend(candidates(history, outcome, available or 0, config, max_gap, stride, cross))
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--cache", required=True)
    p.add_argument("--max-gap", type=float, default=120)
    p.add_argument("--execution-max-age", type=float, default=75)
    p.add_argument("--stride", type=float, default=30)
    p.add_argument("--train-intervals", type=int, default=40)
    p.add_argument("--validation-intervals", type=int, default=20)
    p.add_argument("--test-intervals", type=int, default=16)
    p.add_argument("--build-only", action="store_true")
    p.add_argument("--cross-asset", action="store_true")
    args = p.parse_args()
    if min(args.train_intervals, args.validation_intervals, args.test_intervals) < 1:
        p.error("Fold sizes must be positive")
    config = replace(Config(), max_age=args.execution_max_age)
    cache = Path(args.cache)
    if cache.exists():
        rows = [json.loads(line) for line in cache.read_text(encoding="utf-8").splitlines()]
    else:
        rows = load_candidates(args.db, config, args.max_gap, args.stride, args.cross_asset)
        cache.write_text("".join(json.dumps(r, allow_nan=False)+"\n" for r in rows), encoding="utf-8")
    result = ({"candidate_rows": len(rows), "status": "cache_ready"} if args.build_only else
              evaluate(rows, args.train_intervals, args.validation_intervals, args.test_intervals))
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
