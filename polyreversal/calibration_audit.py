"""Read-only calibration and temporal audit of a frozen sequence artifact."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .sequential_research import probability, select, outcomes


def audit(rows, artifact):
    cutoff = artifact["forward_start"]
    if cutoff <= artifact["frozen_at"]:
        raise ValueError("Forward boundary must follow freezing")
    forward = [r for r in rows if r["start"] >= cutoff and r["ts"] >= cutoff]
    if not forward:
        return {"status": "no_forward_rows"}
    counts = Counter(r["market"] for r in forward)
    probs = [probability(artifact["model"], r["features"]) for r in forward]
    bins = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r, p in zip(forward, probs):
        w = 1/counts[r["market"]]
        b = bins[min(9, int(p*10))]
        b[0] += w
        b[1] += w*p
        b[2] += w*int(r["success"])
    total = sum(b[0] for b in bins.values())
    reliability = [{"bin": k, "market_weight": n, "predicted": p/n, "observed": y/n}
                   for k,(n,p,y) in sorted(bins.items())]
    brier = sum((p-int(r["success"]))**2/counts[r["market"]]
                for r,p in zip(forward, probs))/total
    ece = sum(b["market_weight"]*abs(b["predicted"]-b["observed"]) for b in reliability)/total
    return {"status": "evaluated", "markets": len(counts), "rows": len(forward),
            "market_weighted_brier": brier, "market_weighted_ece": ece,
            "reliability": reliability,
            "policy": outcomes(forward, select(forward, probs, artifact["threshold"])),
            "baseline": outcomes(forward, select(forward, [1]*len(forward), 0)),
            "warning": "Calibration bins are descriptive and correlated within markets. "
                       "This check cannot verify original training provenance."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--artifact", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(line) for line in Path(a.cache).read_text(encoding="utf-8").splitlines() if line]
    artifact = json.loads(Path(a.artifact).read_text(encoding="utf-8"))
    result = audit(rows, artifact)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
