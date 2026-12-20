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
from .hedge_diagnostic import diagnose
from .prearmed_hedge_simulator import PrearmedHedgeSimulator, scheduled_target
from .simulator import Config


def executable_fills(snapshot, side, quantity, limit, slippage=0):
    """Return price-level fills and their fee-inclusive cost, or None."""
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
            return levels, sum(p*q for p, q in levels)+fill_fee(levels, snapshot.fee_rate)
    return None


def executable_cost(snapshot, side, quantity, limit, slippage=0):
    result = executable_fills(snapshot, side, quantity, limit, slippage)
    return result[1] if result else None


def pair_cost_details(first, second, quantity):
    """Reconcile matched, nonnegative acquisition costs per share."""
    if quantity <= 0 or min(first, second) < 0:
        raise ValueError("Positive quantity and nonnegative costs required")
    a, b = first/quantity, second/quantity
    total = (first+second)/quantity
    if total+1e-12 < max(a, b):
        raise ValueError("Pair cost below an individual acquisition cost")
    return {"first_cost_per_share": a, "second_cost_per_share": b,
            "pair_cost_per_share": total}


def reconcile_candidate(db, market, candidate, latency=1, tolerance=1e-8):
    """Independently reconstruct a saved hindsight candidate from raw books."""
    errors, legs = [], {}
    row = db.execute("SELECT payload FROM markets WHERE id=?", (market,)).fetchone()
    if not row:
        return {"status": "missing_market", "errors": ["missing_market"]}
    metadata = json.loads(row[0])
    side = candidate["first_side"]
    if (side not in ("UP", "DOWN") or not metadata.get("up_id") or
            not metadata.get("down_id") or metadata.get("up_id") == metadata.get("down_id")):
        return {"status": "invalid_identity", "errors": ["invalid_token_identity"]}
    quantity = candidate["quantity"]
    times = [candidate[k] for k in ("first_signal_ts", "first_fill_ts",
                                    "second_signal_ts", "second_fill_ts")]
    if not (times[0]+latency <= times[1]+tolerance and times[1] < times[2]
            and times[2]+latency <= times[3]+tolerance):
        errors.append("invalid_chronology")
    if quantity <= 0:
        return {"status": "invalid_quantity", "errors": ["invalid_quantity"]}
    total = 0.0
    for label, token, signal_ts, fill_ts in (("first", side, *times[:2]),
            ("second", opposite(side), *times[2:])):
        books = []
        for ts in (signal_ts, fill_ts):
            record = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                                (market, ts)).fetchone()
            if not record:
                errors.append(label+"_missing_snapshot")
                break
            snap = Snapshot.parse(json.loads(record[0]))
            if snap.market != market or not snap.start <= ts < snap.end:
                errors.append(label+"_identity_or_time")
            books.append(snap)
        if len(books) != 2:
            continue
        signal, execution = books
        asks = signal.book(token).asks
        if not asks:
            errors.append(label+"_missing_signal_ask")
            continue
        limit = asks[0].price
        remaining, notional, fees, fills = quantity, 0.0, 0.0, []
        for level in execution.book(token).asks:
            if level.price > limit+tolerance:
                break
            take = min(remaining, level.size)
            fills.append([level.price, take])
            notional += level.price*take
            fees += take*execution.fee_rate*level.price*(1-level.price)
            remaining -= take
            if remaining <= tolerance:
                break
        if remaining > tolerance:
            errors.append(label+"_insufficient_depth")
        if quantity < execution.minimum(token):
            errors.append(label+"_below_minimum")
        total += notional+fees
        legs[label] = {"side": token, "signal_ask": limit, "fills": fills,
                       "notional": notional, "fee": fees, "quantity": quantity-remaining,
                       "signal_ts": signal_ts, "fill_ts": fill_ts}
    cost = total/quantity
    if abs(cost-candidate["pair_cost_per_share"]) > tolerance:
        errors.append("reported_cost_mismatch")
    if len(legs) == 2 and cost+tolerance < max(
            (v["notional"]+v["fee"])/quantity for v in legs.values()):
        errors.append("cost_below_leg")
    return {"status": "passed" if not errors else "failed", "errors": errors,
            "slug": metadata.get("slug"), "quantity": quantity, "legs": legs,
            "reconstructed_cost_per_share": cost,
            "reported_cost_per_share": candidate["pair_cost_per_share"],
            "scope": "Hindsight displayed depth, zero slippage, no queue or portfolio competition"}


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
            elif depth <= 1e-9:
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


def candidate_entry_checks(candidate, history, config):
    """Direct rule checks at the hindsight candidate's signal, without portfolio claims."""
    if candidate is None:
        return {"status": "no_candidate"}
    signal = history[candidate["first_signal_index"]]
    ask = signal.book(candidate["first_side"]).asks[0].price
    reasons = []
    if ask > config.entry:
        reasons.append("entry_price_above_threshold")
    if signal.end-signal.ts < config.min_remaining:
        reasons.append("insufficient_remaining_time")
    return {"status": "blocked_by_static_rule" if reasons else "static_rules_pass",
            "reasons": reasons, "signal_ts": signal.ts, "ask": ask,
            "remaining_seconds": signal.end-signal.ts,
            "note": "Portfolio capacity, prior requests, risk and execution require ledger evidence."}


def failure_attribution(rows, events, entry_failures, closed_attribution, config):
    """Preserve observed blockers and distinguish facts from unresolved risk state."""
    by_time = {s.ts: s for s in rows}
    result = [{"stage": "entry_execution", **f} for f in entry_failures]
    labels = {"below_minimum_size": "minimum_order_quantity_rejection",
              "reserve_blocked": "capital_reservation_failure",
              "ev_gate_blocked": "predictor_rejection",
              "score_blocked": "predictor_rejection",
              "exposure_limit_rejected": "exposure_limit_rejection",
              "cash_limit_rejected": "cash_limit_rejection",
              "hedge_unfilled": "hedge_order_unfilled"}
    for event in events:
        kind, ts = event["event"], event["ts"]
        if kind == "risk_or_time_blocked":
            s = by_time.get(ts)
            cause = ("insufficient_remaining_time" if s and s.end-ts < config.min_remaining
                     else "risk_or_portfolio_state_unrecorded")
        else:
            cause = labels.get(kind)
        if cause:
            result.append({"stage": "simulator", "ts": ts, "cause": cause})
    for trade in closed_attribution:
        evidence = trade["hedge_evidence"]
        if not evidence.get("status") == "completed_pair":
            result.append({"stage": "hedge_or_settlement", "cause": evidence.get("status", "unknown"),
                           "exit_reason": trade["reason"], "pnl": trade["pnl"]})
    return result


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
    best_quote = best_fill = best_depth = None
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
        fills = executable_fills(rows[j], side, quantity, book.asks[0].price, config.execution_slippage)
        return (j, fills[1], fills[0]) if fills is not None else None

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
                first_depth = executable_cost(rows[first_index], first, quantity, first_ask)
                second_depth = executable_cost(s, second, quantity, b2[0].price)
                if first_depth is not None and second_depth is not None:
                    depth_cost = (first_depth+second_depth)/quantity
                    if best_depth is None or depth_cost < best_depth:
                        best_depth = depth_cost
                second_fill = fills_now[second]
                if fill is None or second_fill is None or rows[fill[0]].ts >= s.ts:
                    continue
                costs = pair_cost_details(fill[1], second_fill[1], quantity)
                total = costs["pair_cost_per_share"]
                if best_fill is None or total < best_fill["pair_cost_per_share"]:
                    best_fill = {"first_side": first, "first_signal_ts": ts,
                        "first_fill_ts": rows[fill[0]].ts, "second_signal_ts": s.ts,
                        "second_fill_ts": rows[second_fill[0]].ts, "quantity": quantity,
                        **costs, "first_fills": fill[2], "second_fills": second_fill[2],
                        "second_signal_ask": b2[0].price,
                        "profit_before_other_costs": quantity*(1-total),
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
              "best_depth_only_pair_cost": best_depth,
              "opportunity_funnel": {
                  "A_historical_shape": desirable,
                  "B_profitable_quoted_pair": quoted_pair,
                  "C_depth_supported_pair": best_depth is not None and best_depth <= 1-margin,
                  "D_latency_adjusted_pair": executable,
                  "E_causal_static_rules_pass_at_best_candidate":
                      candidate_entry_checks(best_fill, rows, config)["status"] == "static_rules_pass",
                  "F_portfolio_permission": "requires_portfolio_ledger",
                  "G_isolated_completed_pair": None},
              "best_execution_candidate": best_fill, "reference_samples": len(reference),
              "reference_min_bps": min(reference) if reference else None,
              "reference_max_bps": max(reference) if reference else None,
              "reference_note": "Reference is informational; spot may differ from the settlement oracle.",
              "candidate_entry_checks": candidate_entry_checks(best_fill, rows, config),
              "coverage_complete": rows[0].ts-rows[0].start <= config.max_age and
                  rows[-1].end-rows[-1].ts <= config.max_age and
                  all(b-a <= config.max_age for a, b in zip(stamps, stamps[1:]))}
    if desirable:
        market = rows[0].market
        known = outcome in ("UP", "DOWN") and resolved_at is not None and as_of is not None and resolved_at <= as_of
        replay = PrearmedHedgeSimulator(config).run(rows, {market: outcome} if known else {}, as_of=as_of,
            resolution_times={market: resolved_at} if known else {}, audit=True, save_checkpoint=True)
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
            "closed_trade_attribution": [
                {"pnl": t["pnl"], "reason": t["reason"], "timeline": t["timeline"],
                 "hedge_evidence": diagnose(t, rows, config,
                     lambda elapsed: scheduled_target(config.pair_target, max(0, elapsed-config.latency)))}
                for t in replay["checkpoint"]["trades"]],
            "execution_events": replay["execution_audit"],
            "diagnostic_reasons": reasons}
        result["opportunity_funnel"]["G_isolated_completed_pair"] = any(
            e["event"] == "completed" and e.get("reason") == "pair"
            for e in replay["execution_audit"])
        isolated = result["isolated_baseline"]
        isolated["failure_attribution"] = failure_attribution(rows, replay["execution_audit"],
            isolated["entry_failures"], isolated["closed_trade_attribution"], config)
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
        counts, graphs, by_coin = Counter(), [], {}
        for market, group in groupby(cursor, key=lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            graph = inspect(history, config, group[0][2], group[0][3], cutoff)
            counts[graph["status"]] += 1
            coin_counts = by_coin.setdefault(history[0].coin, Counter())
            coin_counts["markets"] += 1
            coin_counts[graph["status"]] += 1
            if graph["desirable"]:
                graphs.append({"market": market, "coin": history[0].coin, **graph})
                coin_counts["latency_depth_candidates"] += int(graph["latency_depth_candidate"])
                isolated = graph["isolated_baseline"]["events"]
                for event in ("entry_requested", "entry_fill", "entry_unfilled", "hedge_fill", "completed"):
                    coin_counts[event] += isolated.get(event, 0)
    return {"as_of": cutoff, "hours": hours, "counts": dict(counts),
            "by_coin": {k: dict(v) for k, v in by_coin.items()}, "desirable_graphs": graphs,
            "warning": "Hindsight diagnostics on sampled books. Partial coverage and spot reference can differ "
                       "from settlement. Candidate fills exclude portfolio competition and live queue priority."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=2)
    p.add_argument("--output", required=True)
    p.add_argument("--reconcile-report", help="Reconstruct candidates in an existing graph report")
    a = p.parse_args()
    if a.reconcile_report:
        report = json.loads(Path(a.reconcile_report).read_text(encoding="utf-8"))
        with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            rows = [{"market": g["market"], "coin": g["coin"],
                     **reconcile_candidate(db, g["market"], g["best_execution_candidate"])}
                    for g in report["desirable_graphs"] if g.get("best_execution_candidate")]
        result = {"source_report": a.reconcile_report, "source_watermark": report.get("watermark", report.get("as_of")),
                  "rows": rows,
                  "counts": dict(Counter(r["status"] for r in rows))}
    else:
        result = run(a.db, a.hours)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["counts"], indent=2))

if __name__ == "__main__":
    main()
