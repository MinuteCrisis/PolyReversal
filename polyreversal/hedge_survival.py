"""Estimate competing hedge and failure incidence from simulated timelines."""
import argparse
import json
from pathlib import Path


def observation(row, horizon=600):
    if not row["filled"]:
        return None
    timeline = row.get("timeline", [])
    opened = next((e["ts"] for e in timeline if e["state"] == "WAITING_FOR_REVERSAL"), None)
    closed = next((e["ts"] for e in timeline if e["state"] == "COMPLETED"), None)
    if not row["success"]:
        closed = next((e["ts"] for e in timeline if e["state"] == "HOLD_TO_SETTLEMENT"), closed)
    if opened is None or closed is None or closed < opened:
        return None
    elapsed = closed-opened
    # A non-pair close prevents a subsequent hedge in this trade.
    return (min(elapsed, horizon), ("hedge" if row["success"] else "failure")
            if elapsed <= horizon else "censored")


def incidence(observations):
    """Aalen-Johansen cumulative incidence with right censoring."""
    at_risk = len(observations)
    survival, hedge = 1.0, 0.0
    for t in sorted({t for t, _ in observations}):
        events = [kind for time,kind in observations if time == t]
        wins = events.count("hedge")
        failures = events.count("failure")
        if at_risk:
            hedge += survival*wins/at_risk
            survival *= 1-(wins+failures)/at_risk
        at_risk -= len(events)
    return hedge


def evaluate(rows, horizon=600, prior=20):
    if horizon <= 0 or prior < 1:
        raise ValueError("Invalid settings")
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(r["market"], r)
    rows = list(first.values())
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(len(periods)*.7)]
    train = [r for r in rows if r["start"] < cutoff and r["available"] <= cutoff]
    test = [r for r in rows if r["start"] >= cutoff]
    def bucket(r):
        return int(r["features"]["hedge_gap"] > .20)
    obs = [o for r in train if (o := observation(r, horizon)) is not None]
    if not obs or not test:
        return {"status": "insufficient_labels"}
    pooled = incidence(obs)
    estimates, counts = {}, {}
    for k in (0, 1):
        group = [o for r in train if bucket(r) == k
                 and (o := observation(r, horizon)) is not None]
        counts[k] = len(group)
        estimates[k] = (len(group)*incidence(group)+prior*pooled)/(len(group)+prior)
    selected = [r for r in test if estimates[bucket(r)] >= .5]
    pnl = sum(r["pnl"] for r in selected)
    return {"status": "evaluated", "cutoff": cutoff, "training_filled": len(obs),
            "test_eligible": len(test), "horizon_seconds": horizon, "pooled_incidence": pooled,
            "bucket_incidence": estimates, "bucket_counts": counts,
            "training_censored": sum(kind == "censored" for _,kind in obs),
            "selected": len(selected), "policy_pnl": pnl,
            "baseline_pnl": sum(r["pnl"] for r in test), "policy_per_eligible": pnl/len(test),
            "warning": "Conditional on simulated entry fills. Non-pair closes are competing "
                       "events; horizon truncation is right censoring. Fixed .5 gate, "
                       "isolated fee-adjusted simulated P&L, no shared capital."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
