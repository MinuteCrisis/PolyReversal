"""Export a local, human-reviewed work packet for Paperclip task creation."""
import argparse
import json
import math
from pathlib import Path


def packet(calibration=None, graph=None):
    # Only export explicitly selected aggregate fields. Never copy raw
    # environment, wallet credentials, market payloads or filesystem paths.
    def numbers(data, keys):
        return {k: data[k] for k in keys if type(data.get(k)) in (int, float) and math.isfinite(data[k])}
    evidence = {}
    if calibration and calibration.get("status") == "evaluated":
        evidence["calibration"] = numbers(calibration,
            ("markets", "market_weighted_brier", "market_weighted_ece"))
    if graph and graph.get("status") == "evaluated":
        evidence["lead_lag"] = {
            name: numbers(metrics, ("brier", "net_per_eligible_at_half"))
            for name, metrics in graph.get("metrics", {}).items()
            if name in ("fixed_cross", "lead_lag")}
    return {"format": "polyreversal-local-review-v1", "evidence": evidence, "tasks": [
        {"role": "research", "title": "Evaluate fresh reversal signals",
         "acceptance": ["Use chronological held-out markets and available-at timestamps",
                        "Report net P&L per eligible opportunity and uncertainty"]},
        {"role": "review", "title": "Audit execution and data leakage",
         "acceptance": ["Check fees, latency, depth, partial fills and unhedged losses",
                        "Review training provenance and missing-data exclusions"]},
        {"role": "operations", "title": "Review paper service health",
         "acceptance": ["Read public-data and paper portfolio reports",
                        "Keep live orders and credentials outside research tasks"]}]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--calibration")
    p.add_argument("--graph")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8")) if path else None
    result = packet(read(a.calibration), read(a.graph))
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
