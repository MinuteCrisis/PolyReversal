"""Research-only independent signal evaluation and forward feasibility monitoring."""
import argparse
import hashlib
import json
import logging
import math
import sqlite3
import time
from collections import Counter
from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from .controller import drawdown_scale
from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot, fee
from .payoff_shadow import connect_source, source_config, signature as policy_signature
from .prearmed_hedge_simulator import PrearmedHedgeSimulator, scheduled_target
from .sizing import limits

MAX_GAP = 15


def diagnostic_signature(artifact):
    return hashlib.sha256((policy_signature(artifact)+
        Path(__file__).read_text(encoding="utf-8")).encode()).hexdigest()


def minimum_equity(config, peak, rate, minimum):
    """Lowest cost-basis equity supporting the minimum under the frozen controller."""
    target = scheduled_target(config.pair_target, config.max_wait)
    unit = config.entry+fee(1, config.entry, rate)
    def capacity(equity):
        scale = (drawdown_scale(equity, peak, config.controller_drawdown, config.controller_min_scale)
                 if config.controller == "drawdown" else 1.)
        risk = limits(config, equity, equity, scale)
        return min(risk.initial/unit, risk.exposure/(target+rate/2))
    lo, hi = 0., max(peak, config.balance, 1.)
    while capacity(hi) < minimum and hi < 1e9:
        hi *= 2
    if capacity(hi) < minimum:
        return None
    for _ in range(48):
        mid = (lo+hi)/2
        if capacity(mid) >= minimum:
            hi = mid
        else:
            lo = mid
    return hi


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts is not None else None


def worst_case(trade):
    """Maximum cumulative cash at risk across the observed fill sequence."""
    shares = {"UP": 0., "DOWN": 0.}
    cost = worst = 0.
    for f in sorted(trade.get("fills", []), key=lambda x: x["ts"]):
        sign = 1 if f["action"] == "buy" else -1
        shares[f["side"]] += sign*f["quantity"]
        cost += sign*f["notional"]+f.get("fee", 0.)
        worst = max(worst, cost-min(shares.values()))
    return max(0., worst)


def coverage(history, signal_ts, end, max_gap=MAX_GAP):
    times = [s.ts for s in history if s.ts >= signal_ts]
    if not times:
        return {"complete": False, "largest_gap": None}
    gaps = [times[0]-signal_ts, end-times[-1]]+[b-a for a,b in zip(times, times[1:])]
    return {"complete": max(gaps) <= max_gap, "largest_gap": max(gaps)}


def observed_prefix(history, signal_ts, config, policy):
    """Record only the contiguous observed prefix of a censored signal."""
    prefix = []
    for s in history:
        if prefix and s.ts >= signal_ts and s.ts-prefix[-1].ts > MAX_GAP:
            if s.ts == signal_ts:
                prefix = []
            else:
                break
        prefix.append(s)
    if not prefix or prefix[-1].ts < signal_ts:
        return {"status": "no_contiguous_observation"}
    result = {"through": prefix[-1].ts, "net_pnl": None, "status": "censored"}
    for name, sim in (("baseline", PrearmedHedgeSimulator(config)),
                      ("payoff", DelayedMergeSimulator(config, payoff_policy=policy))):
        replay = sim.run(prefix, {}, as_of=prefix[-1].ts, audit=True)
        positions = replay["open_positions"]
        trades = replay["trade_details"]
        result[name] = {"open_positions": positions, "closed_trades": trades,
            "events": replay["execution_audit"],
            "worst_observed_loss": max((worst_case(t) for t in [*positions, *trades]), default=0.)}
    return result


def independent_replay(history, outcome, resolved, config, policy, stress=False, accepts=True):
    """Fresh $25 per signal. The frozen gate is replayed with original features."""
    execution = replace(config, latency=max(config.latency, 3), execution_depth=.5,
                        execution_slippage=.01) if stress else config
    results = {}
    for name, simulator in (
        ("baseline", PrearmedHedgeSimulator(execution)),
        ("payoff", DelayedMergeSimulator(execution, payoff_policy=policy if not stress else None))):
        if name == "payoff" and stress and not accepts:
            results[name] = {"status": "frozen_gate_rejected", "net_pnl": 0., "trades": [],
                "completed_pairs": 0, "partial_or_failed_hedge": False, "worst_case_loss": 0.,
                "partial_hedge_fills": 0, "fees": 0., "rejections": {"payoff_gate_blocked": 1}, "events": []}
            continue
        r = simulator.run(history, {history[0].market: outcome}, as_of=resolved,
                          resolution_times={history[0].market: resolved}, audit=True)
        trades = r["trade_details"]
        fills = [f for t in trades for f in t.get("fills", [])]
        events = r["execution_audit"]
        reasons = Counter(e.get("reason", e["event"]) for e in events
                          if "blocked" in e["event"] or "rejected" in e["event"]
                          or e["event"] in ("entry_unfilled", "entry_expired", "below_minimum_size", "reserve_blocked"))
        partial_hedges = 0
        for trade in trades:
            entry = sum(f["quantity"] for f in trade.get("fills", []) if f.get("leg") == "entry")
            partial_hedges += sum(0 < f["quantity"] < entry-1e-9 for f in trade.get("fills", [])
                                  if f.get("leg") == "hedge")
        results[name] = {"status": "closed" if trades else "no_completed_trade",
            "net_pnl": sum(t["pnl"] for t in trades) if trades else 0.,
            "trades": trades, "completed_pairs": sum(bool(t.get("completed_pair")) for t in trades),
            "partial_or_failed_hedge": bool(any(not t.get("completed_pair") for t in trades)
                or any(e["event"] == "hedge_unfilled" for e in events)),
            "partial_hedge_fills": partial_hedges,
            "worst_case_loss": max((worst_case(t) for t in trades), default=0.),
            "fees": sum(f.get("fee", 0.) for f in fills), "rejections": dict(reasons),
            "events": events}
    return results


def sizing(cp, config, now, minimums, fee_rate):
    """Mirror the forward simulators' cost-basis sizing at the configured entry cap."""
    positions = list(cp.get("positions", {}).values())
    cash = cp["cash"]
    equity = max(0., cash+sum(p["cost"]*p["qty"]/p["original_qty"]+p["hedge_cost"]
                              for p in positions if p["original_qty"] > 0))
    peak = max(cp.get("peak_equity", config.balance), equity)
    scale = (drawdown_scale(equity, peak, config.controller_drawdown, config.controller_min_scale)
             if config.controller == "drawdown" else 1.)
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    risk = limits(config, equity, cp.get("day_open", {}).get(day, equity), scale)
    target = scheduled_target(config.pair_target, config.max_wait)
    unit = config.entry+fee(1, config.entry, fee_rate)
    entry_qty = risk.initial/unit
    exposure_qty = risk.exposure/(target+fee_rate/2)
    qty = math.floor(100*min(entry_qty, exposure_qty)+1e-9)/100
    reserved = sum(p["reserved"] for p in positions)
    available = max(0., cash-reserved-risk.reserve)
    reserve_needed = qty*(unit+1-config.entry+fee_rate/4)
    daily = cp.get("daily", {}).get(day, 0.)
    result = []
    for minimum in sorted(set(minimums)):
        reason = ("position_limit" if len(positions) >= config.max_positions else
                  "daily_loss" if daily <= -risk.daily_loss else
                  "minimum_exceeds_exposure" if exposure_qty < minimum else
                  "minimum_exceeds_entry_budget" if entry_qty < minimum else
                  "minimum_after_rounding" if qty < minimum else
                  "cash_reservation" if available+1e-9 < reserve_needed else None)
        result.append({"minimum_shares": minimum, "eligible": reason is None, "blocking_reason": reason,
                       "minimum_equity_at_current_peak": minimum_equity(config, peak, fee_rate, minimum)})
    return {"starting_balance": config.balance, "equity": equity, "cash": cash,
            "reserved": reserved, "cash_floor": risk.reserve, "available_capital": available,
            "controller_scale": scale, "peak_equity": peak, "gross_exposure_limit": risk.exposure,
            "entry_budget": risk.initial, "entry_cap_price": config.entry,
            "max_target": target, "fee_rate": fee_rate, "entry_quantity_bound": entry_qty,
            "exposure_quantity_bound": exposure_qty, "max_order_shares": qty,
            "minimum_checks": result, "open_positions": len(positions)}


def live_status(src, journal, config, now):
    saved = json.loads(journal.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])
    settings = {k: json.loads(v) for k,v in src.execute(
        "SELECT key,value FROM settings WHERE key IN ('predictor_heartbeat','predictor_status','bot_heartbeat','bot_status')")}
    latest = src.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
    active = []
    for (raw,) in src.execute("""SELECT payload FROM markets WHERE json_extract(payload,'$.end')>?
                                 AND json_extract(payload,'$.start')<=?""", (now, now)):
        m = json.loads(raw)
        active.append({"market": m["market"], "coin": m["coin"], "min_up": m.get("min_up"),
                       "min_down": m.get("min_down"), "fee_rate": m.get("fee_rate")})
    sizing_metadata = active.copy()
    if not sizing_metadata and latest is not None:
        for (raw,) in src.execute("""SELECT payload FROM markets WHERE json_extract(payload,'$.start')<=?
                                  AND json_extract(payload,'$.end')>?""", (latest, latest)):
            m = json.loads(raw)
            sizing_metadata.append({"market": m["market"], "coin": m["coin"], "min_up": m.get("min_up"),
                                    "min_down": m.get("min_down"), "fee_rate": m.get("fee_rate")})
    # A collector write can arrive between capturing now and opening the read snapshot.
    fresh = bool(active and latest is not None and -2 <= now-latest <= 30)
    portfolios = {}
    for name, cp in saved["checkpoints"].items():
        scenarios = []
        for m in sizing_metadata:
            if m["min_up"] and m["min_down"] and m["fee_rate"] is not None:
                scenarios.append({"coin": m["coin"], "market": m["market"], **sizing(
                    cp, config, saved["watermark"], [max(m["min_up"], m["min_down"])], m["fee_rate"])})
        signals = journal.execute("SELECT count(*) FROM signals").fetchone()[0]
        requested = journal.execute("""SELECT count(distinct e.market) FROM events e JOIN signals s ON s.market=e.market
            WHERE e.model=? AND json_extract(e.payload,'$.event')='entry_requested'""", (name,)).fetchone()[0]
        fills = journal.execute("""SELECT count(distinct e.market) FROM events e JOIN signals s ON s.market=e.market
            WHERE e.model=? AND json_extract(e.payload,'$.event')='entry_fill'""", (name,)).fetchone()[0]
        closed = journal.execute("SELECT count(*) FROM closed WHERE model=?", (name,)).fetchone()[0]
        events = Counter()
        for (raw,) in journal.execute("SELECT payload FROM events WHERE model=?", (name,)):
            e = json.loads(raw)
            if "blocked" in e["event"] or "rejected" in e["event"] or e["event"] in ("entry_unfilled","entry_expired"):
                events[e.get("reason", e["event"])] += 1
        exemplar = scenarios[0] if scenarios else sizing(cp, config, saved["watermark"], [], .05)
        eligible = any(x["minimum_checks"][0]["eligible"] for x in scenarios)
        blocks = sorted({x["minimum_checks"][0]["blocking_reason"] for x in scenarios
                         if x["minimum_checks"][0]["blocking_reason"]})
        if not fresh:
            blocks.append("market_data_stale_or_no_active_market")
        policy_accepts = (signals if name == "baseline" else journal.execute(
            "SELECT count(*) FROM signals WHERE json_extract(payload,'$.payoff_policy_accepts')=1").fetchone()[0])
        portfolios[name] = {"starting_balance": config.balance,
            "current_balance": exemplar["equity"] if exemplar else None,
            "available_capital": exemplar["available_capital"] if exemplar else None,
            "max_allowed_order_shares": exemplar["max_order_shares"] if exemplar else None,
            "minimum_executable_orders": sorted({x["minimum_checks"][0]["minimum_shares"] for x in scenarios}),
            "max_order_shares_by_market": {x["market"]: x["max_order_shares"] for x in scenarios},
            "trading_status": ("blocked_stale_market_data" if not fresh else
                "eligible_subject_to_signal_and_policy" if eligible else "blocked" if scenarios else "metadata_unavailable"),
            "sizing_metadata_is_current": fresh,
            "blocking_reasons": blocks, "signals_received": signals, "policy_accepted_signals": policy_accepts,
            "accepted_signals": requested, "rejected_signals": signals-requested,
            "actual_paper_net_pnl": sum(t["pnl"] for t in cp.get("trades", [])),
            "accepted_order_signals": requested, "signals_without_order": signals-requested,
            "filled_signals": fills, "completed_trades": closed, "rejection_event_counts": dict(events),
            "sizing_by_market": scenarios}
    gaps = src.execute("""WITH x AS (SELECT market,ts,lag(ts) OVER(PARTITION BY market ORDER BY ts) prev
        FROM snapshots WHERE ts>=?) SELECT count(*),sum(ts-prev>15),max(ts-prev) FROM x""", (now-3600,)).fetchone()
    return {"as_of": now, "watermark": now, "latest_market_timestamp": latest, "worker_watermark": saved["watermark"],
            "latest_successful_worker_update_estimate": saved["watermark"]+10,
            "worker_update_age_seconds": max(0, now-saved["watermark"]-10),
            "collector": {k:v for k,v in settings.items() if k.startswith("predictor")},
            "collector_heartbeat_age": now-settings.get("predictor_heartbeat", 0),
            "bot_heartbeat_age": now-settings.get("bot_heartbeat", 0),
            "coverage_last_hour": {"snapshots": gaps[0], "internal_gaps_over_15s": gaps[1] or 0,
                                   "largest_gap_seconds": gaps[2], "latest_age": max(0., now-latest) if latest else None},
            "collector_data_healthy": fresh, "active_market_count": len(active),
            "sizing_metadata_timestamp": now if fresh else latest,
            "portfolios": portfolios, "active_metadata": active}


def update(source, journal_path, state_path, artifact_path, now=None):
    now = time.time() if now is None else now
    paths = list(map(Path, (source, journal_path, state_path, artifact_path)))
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("Source, journal, diagnostic state and artifact must be separate")
    artifact = json.loads(paths[3].read_text(encoding="utf-8"))
    from .simulator import Config
    config = Config(**artifact["config"])
    if config.balance != 25 or artifact.get("mode") != "paper_only":
        raise ValueError("Frozen $25 paper artifact required")
    policy = {"model": artifact["model"], "threshold": artifact["threshold"]}
    signature = diagnostic_signature(artifact)
    paths[2].parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_source(source)) as src, closing(connect_source(journal_path)) as journal, \
         closing(sqlite3.connect(state_path, timeout=5)) as state:
        src.execute("BEGIN")
        journal.execute("BEGIN")
        state.executescript("""CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY, signature TEXT);
            CREATE TABLE IF NOT EXISTS diagnostics (market TEXT PRIMARY KEY, signal_ts REAL,
                status TEXT, payload TEXT NOT NULL);""")
        state.execute("BEGIN IMMEDIATE")
        old = state.execute("SELECT signature FROM meta WHERE id=1").fetchone()
        if old and old[0] != signature:
            raise ValueError("Diagnostic implementation or policy changed. Preserve state and use a new file.")
        state.execute("INSERT OR IGNORE INTO meta VALUES (1,?)", (signature,))
        live = live_status(src, journal, config, now)
        watermark = live["worker_watermark"]
        start = json.loads(journal.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])["start"]
        for market, ts, raw in journal.execute("SELECT market,ts,payload FROM signals WHERE ts<=? ORDER BY ts", (watermark,)):
            prior = state.execute("SELECT status,payload FROM diagnostics WHERE market=?", (market,)).fetchone()
            if prior and (prior[0] == "evaluated" or
                          (prior[0] == "censored" and "observed_prefix" in json.loads(prior[1]))):
                continue
            signal = json.loads(raw)
            events = {}
            for name in ("baseline", "payoff"):
                events[name] = [json.loads(r[0]) for r in journal.execute(
                    "SELECT payload FROM events WHERE model=? AND market=? AND ts<=? ORDER BY ts,id",
                    (name, market, watermark))]
            original = {}
            for name, es in events.items():
                requested = any(e["event"] == "entry_requested" for e in es)
                filled = any(e["event"] == "entry_fill" for e in es)
                reasons = [e.get("reason", e["event"]) for e in es if
                    "blocked" in e["event"] or "rejected" in e["event"] or e["event"] in ("below_minimum_size","reserve_blocked")]
                original[name] = {"order_requested": requested, "filled": filled,
                    "could_execute": True if filled else False if requested or reasons else None,
                    "could_submit": requested,
                    "reasons": sorted(set(reasons))}
            market_row = src.execute("SELECT payload,outcome,resolved_at FROM markets WHERE id=?", (market,)).fetchone()
            payload = {"market": market, "signal_ts": ts, "signal": signal, "original_portfolio": original}
            status = "pending"
            if market_row:
                meta, outcome, resolved = json.loads(market_row[0]), market_row[1], market_row[2]
                end = meta["end"]
                if (resolved and max(resolved, end+config.settlement_delay)+1 <= watermark
                        and outcome in ("UP","DOWN")):
                    history = [Snapshot.parse(json.loads(r[0])) for r in src.execute(
                        "SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<? ORDER BY ts",
                        (market, max(start, ts-60), end))]
                    cov = coverage(history, ts, end)
                    payload["coverage"] = cov
                    if not cov["complete"]:
                        status = "censored"
                        payload["observed_prefix"] = observed_prefix(history, ts, config, policy)
                    else:
                        status = "evaluated"
                        # The gate decision recorded at the original signal is authoritative.
                        # Stress replays execution on the same frozen policy.
                        as_of = max(resolved, end+config.settlement_delay)+1
                        payload["base"] = independent_replay(history, outcome, as_of, config, policy)
                        payload["conservative"] = independent_replay(history, outcome, as_of, config, policy,
                            True, signal.get("payoff_policy_accepts", False))
                        payload["outcome"] = outcome
                        payload["resolved_at"] = resolved
            state.execute("INSERT OR REPLACE INTO diagnostics VALUES (?,?,?,?)",
                          (market, ts, status, json.dumps(payload, allow_nan=False)))
        counts = Counter(r[0] for r in state.execute("SELECT status FROM diagnostics"))
        constrained = Counter()
        for (raw,) in state.execute("SELECT payload FROM diagnostics"):
            item = json.loads(raw)
            for name, original in item["original_portfolio"].items():
                if not original.get("could_submit") and any(any(word in reason for word in
                        ("minimum", "exposure", "cash_reservation", "daily_loss", "zero_risk_budget"))
                        for reason in original["reasons"]):
                    constrained[name] += 1
        summaries = {}
        for scenario in ("base", "conservative"):
            summaries[scenario] = {}
            for name in ("baseline", "payoff"):
                records = [json.loads(r[0]) for r in state.execute("SELECT payload FROM diagnostics WHERE status='evaluated'")]
                results = [r[scenario][name] for r in records]
                summaries[scenario][name] = {"evaluated": len(results),
                    "hypothetical_net_sum": sum(r["net_pnl"] for r in results),
                    "completed_trades": sum(len(r["trades"]) for r in results),
                    "no_completed_trade": sum(not r["trades"] for r in results),
                    "partial_hedge_fills": sum(r.get("partial_hedge_fills", 0) for r in results),
                    "completed_pairs": sum(r["completed_pairs"] for r in results),
                    "failed_or_partial_hedges": sum(r["partial_or_failed_hedge"] for r in results),
                    "maximum_single_signal_worst_case_loss": max((r["worst_case_loss"] for r in results), default=None)}
        state.commit()
    return {**live, "diagnostic": {"counts": dict(counts), "capital_constrained_signals": dict(constrained),
        "scenarios": summaries,
        "warning": "Each signal starts with a fresh $25. Sums are hypothetical, not achievable portfolio returns."}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--journal", default="data/strategy-forward.sqlite")
    p.add_argument("--state", default="data/signal-feasibility-v6.sqlite")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    p.add_argument("--output", default="reports/feasibility-status.json")
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    def publish():
        result = update(a.db, a.journal, a.state, a.artifact)
        path = Path(a.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        tmp.replace(path)
        return result
    if a.interval is None:
        print(json.dumps(publish(), indent=2))
        return
    if a.interval < 1:
        p.error("Interval must be at least one second")
    from .supervisor import exclusive
    with exclusive(Path(a.state).with_suffix(".lock")):
        while True:
            try:
                publish()
            except Exception:
                logging.exception("Feasibility monitor update failed")
            time.sleep(a.interval)


if __name__ == "__main__":
    main()
