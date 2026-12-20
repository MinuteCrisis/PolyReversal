"""Conservative hypothetical passive fills from public prints. No order submission."""
import argparse
import json
import sqlite3
from decimal import Decimal
from pathlib import Path


def dec(value):
    d = Decimal(str(value))
    if not d.is_finite():
        raise ValueError("Nonfinite decimal")
    return d


def simulate(orders, prints, side_is_aggressor=False, queue_multiplier=2):
    """Consume observed print size against queue ahead, then hypothetical size.

    Each asset may have only one outstanding hypothetical order. Unknown
    aggressor direction is never treated as executable by default.
    """
    multiplier = dec(queue_multiplier)
    if multiplier < 1:
        raise ValueError("Queue multiplier must be at least one")
    orders = sorted(orders, key=lambda o: (o["placed_ms"], o["asset_id"]))
    previous = {}
    states = []
    for o in orders:
        asset = o["asset_id"]
        start, end = int(o["placed_ms"]), int(o["expires_ms"])
        price, qty, ahead = map(dec, (o["price"], o["size"], o["displayed_ahead"]))
        if (o["side"] not in ("BUY", "SELL") or not 0 < price < 1 or qty <= 0
                or ahead < 0 or end <= start or start < previous.get(asset, -1)):
            raise ValueError("Invalid or overlapping hypothetical orders")
        previous[asset] = end
        states.append({"order": o, "price": price, "remaining": qty,
                       "ahead": ahead*multiplier, "filled": Decimal(0), "fills": []})
    seen = set()
    for p in sorted(prints, key=lambda p: (p["received_ms"], p["timestamp_ms"], p["id"])):
        if p["id"] in seen:
            continue
        seen.add(p["id"])
        if not side_is_aggressor:
            continue
        price, qty = dec(p["price"]), dec(p["size"])
        if not 0 < price < 1 or qty <= 0:
            continue
        for s in states:
            o = s["order"]
            if (o["asset_id"] != p["asset_id"] or o.get("market") != p.get("market")
                    or not o["placed_ms"] < p["timestamp_ms"] <= p["received_ms"] < o["expires_ms"]
                    or not s["remaining"]):
                continue
            buy = o["side"] == "BUY"
            if p["side"] != ("SELL" if buy else "BUY"):
                continue
            if (buy and price > s["price"]) or (not buy and price < s["price"]):
                continue
            consumed = min(s["ahead"], qty)
            s["ahead"] -= consumed
            available = qty-consumed
            filled = min(s["remaining"], available)
            if filled:
                s["remaining"] -= filled
                s["filled"] += filled
                s["fills"].append({"print_id": p["id"], "received_ms": p["received_ms"],
                                   "size": str(filled), "price": str(s["price"])})
            break
    return [{"order_id": s["order"].get("id"), "asset_id": s["order"]["asset_id"],
             "filled": str(s["filled"]), "remaining": str(s["remaining"]),
             "queue_ahead_remaining": str(s["ahead"]), "fills": s["fills"]} for s in states]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--orders", required=True, help="Hypothetical order JSON list")
    p.add_argument("--output", required=True)
    p.add_argument("--queue-multiplier", type=float, default=2)
    p.add_argument("--side-is-aggressor", action="store_true",
                   help="Only enable after independently verifying trade side semantics")
    a = p.parse_args()
    orders = json.loads(Path(a.orders).read_text(encoding="utf-8"))
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        prints = [dict(r) for r in db.execute("SELECT * FROM public_trade_prints")]
    result = simulate(orders, prints, a.side_is_aggressor, a.queue_multiplier)
    Path(a.output).write_text(json.dumps({"orders": result, "side_is_aggressor": a.side_is_aggressor,
        "warning": "Hypothetical fills. Side semantics, capture gaps and queue priority are unverified."},
        indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
