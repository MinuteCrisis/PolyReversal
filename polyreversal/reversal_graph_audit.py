"""Hindsight graph diagnostics for sequential complementary purchases."""
import argparse
import json
import sqlite3
import time
from bisect import bisect_left
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fill_fee, opposite
from .prearmed_hedge_simulator import PrearmedHedgeSimulator, scheduled_target
from .simulator import Config


def executable_cost(snapshot, side, quantity, limit, slippage=0):
    remaining, levels = quantity, []
    for level in snapshot.book(side).asks:
        price = level.price+slippage
        if price > limit+1e-9:
            break
        take = min(remaining, level.size)
        if take > 0:
            levels.append((price, take))
            remaining -= take
        if remaining <= 1e-9:
            return sum(p*q for p, q in levels)+fill_fee(levels, snapshot.fee_rate)
    return None


def entry_failure_details(rows, events, config):
    """Attribute observed unfilled attempts to the recorded execution book."""
    by_time = {s.ts: s for s in rows}
    request, details = None, []
    for e in events:
        if e["event"] == "entry_requested":
            request = e
        elif e["event"] in ("entry_unfilled", "entry_expired") and request:
            s = by_time.get(e["ts"])
            asks = s.book(request["side"]).asks if s else ()
            limit, qty = request["limit"], request["quantity"]
            depth = sum(l.size*config.execution_depth for l in asks
                        if l.price+config.execution_slippage <= limit+1e-9)
            if e["event"] == "entry_expired":
                cause = "execution_snapshot_expired"
            elif not asks:
                cause = "missing_asks"
            elif asks[0].price+config.execution_slippage > limit+1e-9:
                cause = "ask_moved_above_limit"
            elif depth < qty-1e-9:
                cause = "insufficient_displayed_depth"
            else:
                cause = "cash_liquidity_or_other_constraint"
            details.append({"signal_ts": request["ts"], "execution_ts": e["ts"], "side": request["side"],
                "limit": limit, "quantity": qty, "execution_best_ask": asks[0].price if asks else None,
                "displayed_depth_at_limit": depth, "cause": cause})
            request = None
        elif e["event"] == "entry_fill":
            request = None
    return details


def inspect(history, config, outcome=None, resolved_at=None, as_of=None, margin=.02, swing=.05,
            reference_bps=1):
    """Inspect observed asks in both orders. Future prices are diagnostic only."""
    if not 0 < margin < 1 or not 0 < swing < 1 or reference_bps <= 0:
        raise ValueError("Margin and swing must be between zero and one")
    rows = sorted((s for s in history if as_of is None or s.ts <= as_of), key=lambda s: s.ts)
    if not rows:
        return {"status": "no_data"}
    if len({s.market for s in rows}) != 1:
        raise ValueError("Inspect one market at a time")
    as_of = rows[-1].ts if as_of is None else as_of
    stamps = [s.ts for s in rows]
    quantity = max(max(s.min_up, s.min_down) for s in rows)
    candidates = {"UP": [], "DOWN": []}
    best_quote = best_fill = None
    reference = [(s.underlying/s.opening-1)*10000 for s in rows
                 if s.underlying and s.opening and s.reference_source]
    reference_states = [1 if x >= reference_bps else -1 for x in reference if abs(x) >= reference_bps]
    reference_reversal = any(a != b for a, b in zip(reference_states, reference_states[1:]))
    def execution(i, side):
        book = rows[i].book(side)
        if not book.asks:
            return None
        j = bisect_left(stamps, rows[i].ts+config.latency)
        if j == len(rows) or stamps[j]-rows[i].ts-config.latency > config.max_age:
            return None
        cost = executable_cost(rows[j], side, quantity, book.asks[0].price, config.execution_slippage)
        return (j, cost) if cost is not None else None

    for i, s in enumerate(rows):
        fills_now = {side: execution(i, side) for side in ("UP", "DOWN")}
        for second in ("UP", "DOWN"):
            first = opposite(second)
            b1, b2 = s.book(first).asks, s.book(second).asks
            if not b1 or not b2:
                continue
            candidates[first] = [v for v in candidates[first] if s.ts-v[0] <= config.max_wait]
            for ts, first_ask, first_index, fill in candidates[first]:
                if s.ts <= ts or b1[0].price-first_ask < swing-1e-9:
                    continue
                quoted = (first_ask+b2[0].price +
                          s.fee_rate*(first_ask*(1-first_ask)+b2[0].price*(1-b2[0].price)))
                if best_quote is None or quoted < best_quote:
                    best_quote = quoted
                second_fill = fills_now[second]
                if fill is None or second_fill is None or rows[fill[0]].ts >= s.ts:
                    continue
                total = (fill[1]+second_fill[1])/quantity
                if best_fill is None or total < best_fill["pair_cost_per_share"]:
                    best_fill = {"first_side": first, "first_signal_ts": ts,
                        "first_fill_ts": rows[fill[0]].ts, "second_signal_ts": s.ts,
                        "second_fill_ts": rows[second_fill[0]].ts, "quantity": quantity,
                        "pair_cost_per_share": total, "profit_before_other_costs": quantity*(1-total),
                        "first_ask": first_ask, "first_signal_index": first_index,
                        "policy_target_at_second": scheduled_target(config.pair_target,
                            max(0, s.ts-rows[fill[0]].ts-config.latency))}
        for side in ("UP", "DOWN"):
            asks = s.book(side).asks
            if asks:
                candidates[side].append((s.ts, asks[0].price, i, fills_now[side]))

    quoted_pair = best_quote is not None and best_quote <= 1-margin
    desirable = reference_reversal or quoted_pair
    executable = best_fill is not None and best_fill["pair_cost_per_share"] <= 1-margin
    result = {"status": "desirable" if desirable else "no_qualifying_swing", "desirable": desirable,
              "reference_reversal": reference_reversal, "profitable_quoted_swing": quoted_pair,
              "margin_required": margin, "swing_required": swing,
              "latency_depth_candidate": executable, "best_quote_pair_cost": best_quote,
              "best_execution_candidate": best_fill, "reference_samples": len(reference),
              "reference_min_bps": min(reference) if reference else None,
              "reference_max_bps": max(reference) if reference else None,
              "reference_note": "Reference is informational; spot may differ from the settlement oracle.",
              "coverage_complete": rows[0].ts-rows[0].start <= config.max_age and
                  rows[-1].end-rows[-1].ts <= config.max_age and
                  all(b-a <= config.max_age for a, b in zip(stamps, stamps[1:]))}
    if desirable:
        market = rows[0].market
        known = outcome in ("UP", "DOWN") and resolved_at is not None and as_of is not None and resolved_at <= as_of
        replay = PrearmedHedgeSimulator(config).run(rows, {market: outcome} if known else {}, as_of=as_of,
            resolution_times={market: resolved_at} if known else {}, audit=True)
        events = Counter(e["event"] for e in replay["execution_audit"])
        reasons = []
        if not executable:
            reasons.append("no_profitable_sequential_fill_candidate")
        if not events["entry_requested"]:
            reasons.append("entry_rule_or_size_or_time")
            if best_fill and best_fill["first_ask"] > config.entry:
                reasons.append("best_candidate_above_entry_limit")
            if best_fill and rows[0].end-best_fill["first_signal_ts"] < config.min_remaining:
                reasons.append("best_candidate_too_late_for_entry")
        if best_fill and best_fill["pair_cost_per_share"] > best_fill["policy_target_at_second"]:
            reasons.append("best_candidate_above_policy_pair_target")
        if events["entry_unfilled"] or events["entry_expired"]:
            reasons.append("entry_not_filled")
        if events["entry_fill"] and not events["hedge_fill"]:
            reasons.append("no_hedge_fill_observed")
        result["isolated_baseline"] = {"events": dict(events), "trades": replay["trades"],
            "net_pnl": replay["net_profit"], "open_positions": len(replay["open_positions"]),
            "entry_failures": entry_failure_details(rows, replay["execution_audit"], config),
            "diagnostic_reasons": reasons}
    return result


def run(path, hours=2, now=None):
    if hours <= 0:
        raise ValueError("Positive window required")
    cutoff = time.time() - 10 if now is None else now
    uri = Path(path).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            LEFT JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=? ORDER BY s.market,s.ts""",
            (cutoff-hours*3600, cutoff))
        counts, graphs = Counter(), []
        for market, group in groupby(cursor, key=lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            graph = inspect(history, config, group[0][2], group[0][3], cutoff)
            counts[graph["status"]] += 1
            if graph["desirable"]:
                graphs.append({"market": market, "coin": history[0].coin, **graph})
    return {"as_of": cutoff, "hours": hours, "counts": dict(counts), "desirable_graphs": graphs,
            "warning": "Hindsight diagnostics on sampled books. Partial coverage and spot reference can differ "
                       "from settlement. Candidate fills exclude portfolio competition and live queue priority."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=2)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["counts"], indent=2))

if __name__ == "__main__":
    main()
