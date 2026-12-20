"""Independent read-only audit of currently listed 15-minute crypto markets."""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from .collector import COINS, GAMMA, array, request


def assess(events, slug):
    markets = [m for event in events for m in event.get("markets", []) if m.get("slug") == slug]
    if not markets:
        return {"status": "missing"}
    if len(markets) != 1:
        return {"status": "ambiguous"}
    m = markets[0]
    reasons = []
    if not m.get("active") or m.get("closed") or m.get("archived"):
        reasons.append("inactive_closed_or_archived")
    if not m.get("acceptingOrders") or not m.get("enableOrderBook"):
        reasons.append("order_book_unavailable")
    if m.get("umaResolutionStatus") not in (None, "", "initialized"):
        reasons.append("resolution_in_progress")
    try:
        outcomes = [str(x).upper() for x in array(m.get("outcomes", []))]
        tokens = array(m.get("clobTokenIds", []))
        if len(outcomes) != 2 or set(outcomes) != {"UP", "DOWN"} or len(tokens) != 2 or len(set(tokens)) != 2:
            reasons.append("invalid_outcomes_or_tokens")
    except (TypeError, ValueError):
        reasons.append("invalid_outcomes_or_tokens")
    return {"status": "attention" if reasons else "listed", "reasons": reasons,
            "condition_id": m.get("conditionId"), "rules": m.get("description", "")}


def inventory(now, fetch=request):
    start = int(now)//900*900
    def one(coin):
        slug = f"{coin.lower()}-updown-15m-{start}"
        try:
            return assess(fetch(GAMMA+"/events?"+urlencode({"slug": slug}),
                                attempts=1, timeout=6), slug)
        except (OSError, ValueError, TypeError) as exc:
            return {"status": "lookup_failed", "error": str(exc)}
    with ThreadPoolExecutor(max_workers=len(COINS)) as pool:
        results = dict(zip(COINS, pool.map(one, COINS)))
    return {"as_of": now, "interval_start": start, "assets": results,
            "scope": "Public listing audit; does not establish account eligibility or executable fills"}


def main():
    p = argparse.ArgumentParser()
    p.parse_args()
    print(json.dumps(inventory(time.time()), indent=2))


if __name__ == "__main__":
    main()
