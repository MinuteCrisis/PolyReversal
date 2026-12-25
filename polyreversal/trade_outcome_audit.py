"""Attribute frozen paper outcomes and validate profitable signal replays."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from .feasibility_monitor import independent_replay
from .hedge_diagnostic import diagnose
from .models import Snapshot
from .pair_quote_audit import inspect as inspect_pair_quotes
from .payoff_shadow import connect_source
from .prearmed_hedge_simulator import scheduled_target
from .simulator import Config
from .sizing import limits
from .strategy_forward import update as forward_update
from .supervisor import exclusive


def audit_trade(trade, outcome, events):
    fills = trade.get("fills", [])
    buys = [fill for fill in fills if fill["action"] == "buy"]
    sales = [fill for fill in fills if fill["action"] == "sell"]
    inventory = {side: sum(fill["quantity"] for fill in buys if fill["side"] == side)
                 - sum(fill["quantity"] for fill in sales if fill["side"] == side)
                 for side in ("UP", "DOWN")}
    paired = min(inventory.values())
    if trade["reason"] == "settlement":
        payout = inventory.get(outcome)
    else:
        payout = paired
    fees = sum(fill["fee"] for fill in fills)
    reconstructed = (payout + sum(fill["notional"] for fill in sales)
                     - sum(fill["notional"] for fill in buys) - fees
                     if fills and payout is not None else None)
    execution = Counter(event["event"] for event in events)
    if reconstructed is None:
        cause = "missing_fill_or_settlement_evidence"
    elif abs(reconstructed - trade["pnl"]) > 1e-7:
        cause = "pnl_reconciliation_mismatch"
    elif trade["reason"] == "settlement" and inventory[trade["side"]] > paired + 1e-8:
        cause = "unhedged_exposure_won" if trade["side"] == outcome else "unhedged_exposure_lost"
    elif trade["reason"] == "pair":
        cause = "paired_payout_above_cost" if trade["pnl"] > 0 else "paired_payout_at_or_below_cost"
    else:
        cause = trade["reason"]
    return {"market": trade["market"], "coin": trade.get("coin"), "side": trade["side"],
            "pnl": trade["pnl"], "reconstructed_pnl": reconstructed, "cause": cause,
            "payout": payout, "fees": fees, "settlement_outcome": outcome,
            "unpaired_shares": max(inventory.values()) - paired, "paired_shares": paired,
            "fills": fills, "timeline": trade.get("timeline", []), "execution_events": dict(execution)}


def day(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()


def books(db, market, start, end):
    return [Snapshot.parse(json.loads(payload)) for (payload,) in db.execute(
        "SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<? ORDER BY ts",
        (market, start, end))]


def tally(summary, pnl):
    summary["signals"] += 1
    summary["net_pnl"] += pnl
    summary["positive_signals"] += pnl > 1e-8
    summary["negative_signals"] += pnl < -1e-8
    summary["flat_signals"] += abs(pnl) <= 1e-8


def compare_execution(result):
    """Separate changes in execution quality from changes in which signals fill."""
    for model, base in result["base"].items():
        stressed = result["conservative"][model]
        base_filled, stressed_filled = bool(base["trades"]), bool(stressed["trades"])
        bucket = ("both_closed" if base_filled and stressed_filled else
                  "base_only_closed" if base_filled else
                  "conservative_only_closed" if stressed_filled else "neither_closed")
        yield model, bucket, base["net_pnl"], stressed["net_pnl"]


def censoring_tipping_point(total, censored):
    """Average omitted result that would put the combined net P&L at zero."""
    return -total/censored if censored else None


def window_coverage(db, start, watermark):
    """Count source observations in each elapsed reporting horizon."""
    result = {}
    for days in (1, 3, 7, 14):
        end = min(watermark, start + days*86400)
        # A bucket demonstrates some capture, regardless of coins or signal count.
        expected = int((end-start)//60)
        observed = db.execute(
            """SELECT count(DISTINCT CAST((ts-?)/60 AS INTEGER)) FROM snapshots
               WHERE ts>=? AND ts<?""", (start, start, start+expected*60)).fetchone()[0]
        result[str(days)] = {"elapsed": watermark >= start+days*86400,
                             "elapsed_full_minutes": expected,
                             "minutes_with_any_snapshot": observed,
                             "minutes_without_snapshots": expected-observed}
    return result


def compare_candidate(source, journal, diagnostic, artifact, overrides, description):
    """Compare one fixed candidate on the same complete-coverage signals."""
    policy = json.loads(Path(artifact).read_text(encoding="utf-8"))
    config = Config(**policy["config"])
    candidate = replace(config, **overrides)
    gate = {key: policy[key] for key in ("model", "threshold")}
    results = defaultdict(lambda: defaultdict(Counter))
    daily = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    loss_cases = []
    with closing(connect_source(source)) as src, closing(connect_source(journal)) as paper, \
            closing(connect_source(diagnostic)) as diag:
        for db in (src, paper, diag):
            db.execute("BEGIN")
        start = json.loads(paper.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])["start"]
        for market, ts, raw in diag.execute(
                "SELECT market,signal_ts,payload FROM diagnostics WHERE status='evaluated' ORDER BY signal_ts"):
            signal = json.loads(raw)
            end = src.execute("SELECT json_extract(payload,'$.end') FROM markets WHERE id=?",
                              (market,)).fetchone()[0]
            history = books(src, market, max(start, ts-60), end)
            as_of = max(signal["resolved_at"], end+config.settlement_delay)+1
            for scenario in ("base", "conservative"):
                replay = independent_replay(history, signal["outcome"], as_of, candidate, gate,
                                            scenario == "conservative",
                                            signal["signal"].get("payoff_policy_accepts", False))
                for model, outcome in replay.items():
                    stored = signal[scenario][model]
                    before = stored["net_pnl"]
                    after = outcome["net_pnl"]
                    metrics = {
                        "signals": 1, "before_pnl": before, "after_pnl": after,
                        "before_loss_count": int(before < -1e-8), "after_loss_count": int(after < -1e-8),
                        "improved": int(after > before+1e-8), "worse": int(after < before-1e-8),
                        "sell_exits": sum(t["reason"] == "risk_exit" for t in outcome["trades"]),
                        "before_pairs": stored["completed_pairs"],
                        "after_pairs": outcome["completed_pairs"],
                    }
                    results[scenario][model].update(metrics)
                    daily[day(ts)][scenario][model].update(metrics)
                    if before < -1e-8:
                        loss_cases.append({"market": market, "signal_ts": ts, "scenario": scenario,
                                           "model": model, "before_pnl": before, "after_pnl": after,
                                           "after_pairs": outcome["completed_pairs"],
                                           "candidate_buy_fills": [fill for trade in outcome["trades"]
                                                                   for fill in trade["fills"]
                                                                   if fill["action"] == "buy"]})
    return {"watermark": time.time(), "results": results, "results_by_utc_day": daily,
            "matched_baseline_loss_cases": loss_cases,
            "policy": description, "overrides": overrides,
            "scope": "Compare the same complete-coverage signals. Each starts with fresh paper capital."}


def sell_stop_comparison(source, journal, diagnostic, artifact):
    return compare_candidate(source, journal, diagnostic, artifact,
                             {"exit_policy": "sell", "stop_bid": .10},
                             "Sell at a bid of $0.10 or less or at the existing hedge timeout.")


def until_expiry_comparison(source, journal, diagnostic, artifact):
    return compare_candidate(source, journal, diagnostic, artifact, {"max_wait": 900},
                             "Keep looking for the hedge until market expiry in 15-minute markets.")


def closed_records(db):
    return {(model, market): (ts, json.loads(raw))
            for model, market, ts, raw in db.execute("SELECT model,market,ts,payload FROM closed")}


def replay_ledger(source, journal, _diagnostic, artifact):
    """Replay the frozen portfolio with shared capital into a temporary journal."""
    with closing(connect_source(journal)) as original:
        original.execute("BEGIN")
        state = json.loads(original.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])
        recorded = closed_records(original)
    with TemporaryDirectory(prefix="polyreversal-ledger-replay-") as folder:
        scratch = Path(folder)/"replay.sqlite"
        forward_update(source, scratch, artifact, now=state["start"]+10)
        replay = forward_update(source, scratch, artifact, now=state["watermark"]+10)
        with closing(connect_source(scratch)) as db:
            reproduced = closed_records(db)
    shared = recorded.keys() & reproduced.keys()
    different = sorted(key for key in shared if recorded[key] != reproduced[key])
    return {"watermark": time.time(), "start": state["start"], "through": state["watermark"],
            "recorded_closed": len(recorded), "replay_closed": len(reproduced),
            "exact_closed_record_matches": len(shared)-len(different),
            "recorded_only": sorted(recorded.keys()-reproduced.keys()),
            "replay_only": sorted(reproduced.keys()-recorded.keys()),
            "different_shared_records": different, "models": replay["models"],
            "scope": "Chronological replay with shared portfolio capital. Saved books are the evidence."}


def run(source, journal, diagnostic, artifact):
    policy = json.loads(Path(artifact).read_text(encoding="utf-8"))
    config = Config(**policy["config"])
    gate = {key: policy[key] for key in ("model", "threshold")}
    with closing(connect_source(source)) as src, closing(connect_source(journal)) as paper, \
            closing(connect_source(diagnostic)) as diag:
        for db in (src, paper, diag):
            db.execute("BEGIN")
        state = json.loads(paper.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])
        coverage = window_coverage(src, state["start"], state["watermark"])
        actual = []
        for model, market, ts, raw in paper.execute(
                "SELECT model,market,ts,payload FROM closed ORDER BY ts,market,model"):
            row = src.execute("SELECT outcome FROM markets WHERE id=?", (market,)).fetchone()
            events = (json.loads(payload) for (payload,) in paper.execute(
                "SELECT payload FROM events WHERE model=? AND market=? AND ts<=? ORDER BY ts,id",
                (model, market, ts)))
            trade = json.loads(raw)
            audit = audit_trade(trade, row[0] if row else None, events)
            if trade["pnl"] < 0 and trade.get("fills"):
                opened = trade["fills"][0]["ts"]
                history = books(src, market, opened, ts)
                audit["observed_hedge_evidence"] = diagnose(
                    trade, history, config, lambda age: scheduled_target(config.pair_target, age))
                audit["maximum_observed_gap_seconds"] = max(
                    (right.ts-left.ts for left, right in zip(history, history[1:])), default=None)
                requested = next((step["ts"] for step in trade["timeline"]
                                  if step["state"] == "FIRST_ORDER_PENDING"), opened)
                market_history = books(src, market, max(state["start"], requested-900), requested+1e-6)
                if market_history:
                    equity = trade["entry_equity"]
                    quantity = max(max(s.min_up, s.min_down) for s in market_history)
                    budget = limits(config, equity, equity, trade.get("risk_scale", 1.)).exposure
                    audit["pre_entry_complete_set_quote"] = inspect_pair_quotes(
                        market_history, quantity, budget, config.latency, config.max_age)
                    audit["pre_entry_complete_set_quote"]["observations"] = len(market_history)
                else:
                    audit["pre_entry_complete_set_quote"] = {"status": "no_observations"}
            actual.append({"model": model, "closed_ts": ts, **audit})
        records = []
        scenario_summary = {}
        daily_scenarios = {}
        execution_buckets = defaultdict(lambda: defaultdict(Counter))
        statuses = dict(diag.execute("SELECT status,count(*) FROM diagnostics GROUP BY status"))
        for market, ts, raw in diag.execute(
                "SELECT market,signal_ts,payload FROM diagnostics WHERE status='evaluated' ORDER BY signal_ts"):
            signal = json.loads(raw)
            for model, bucket, base, stressed in compare_execution(signal):
                execution_buckets[model][bucket].update({
                    "signals": 1, "base_pnl": base, "conservative_pnl": stressed,
                    "conservative_minus_base": stressed-base,
                })
            replays = {}
            for scenario in ("base", "conservative"):
                for model, result in signal[scenario].items():
                    empty = {"signals": 0, "positive_signals": 0, "negative_signals": 0,
                             "flat_signals": 0, "net_pnl": 0.}
                    tally(scenario_summary.setdefault(scenario, {}).setdefault(model, empty.copy()),
                          result["net_pnl"])
                    daily_models = daily_scenarios.setdefault(day(ts), {}).setdefault(scenario, {})
                    tally(daily_models.setdefault(model, empty), result["net_pnl"])
                    if not result["trades"]:
                        continue
                    audits = [audit_trade(t, signal["outcome"], result["events"]) for t in result["trades"]]
                    record = {"market": market, "signal_ts": ts, "utc_day": day(ts),
                              "scenario": scenario, "model": model, "net_pnl": result["net_pnl"],
                              "trades": audits}
                    if result["net_pnl"] > 1e-8:
                        if scenario not in replays:
                            meta = json.loads(src.execute(
                                "SELECT payload FROM markets WHERE id=?", (market,)).fetchone()[0])
                            end = meta["end"]
                            history = books(src, market, max(state["start"], ts-60), end)
                            as_of = max(signal["resolved_at"], end+config.settlement_delay)+1
                            replays[scenario] = independent_replay(
                                history, signal["outcome"], as_of, config, gate,
                                scenario == "conservative",
                                signal["signal"].get("payoff_policy_accepts", False))
                        replay = replays[scenario]
                        record["saved_book_replay_matches"] = (
                            replay[model]["trades"] == result["trades"]
                            and replay[model]["events"] == result["events"])
                        if scenario == "base":
                            stressed = signal["conservative"][model]
                            record["same_signal_conservative_pnl"] = stressed["net_pnl"]
                            record["same_mechanism_under_stress"] = (
                                stressed["net_pnl"] > 1e-8
                                and {t["cause"] for t in audits} == {
                                    audit_trade(t, signal["outcome"], stressed["events"])["cause"]
                                    for t in stressed["trades"]})
                    records.append(record)
    for models in scenario_summary.values():
        for summary in models.values():
            summary["censored_signals"] = statuses.get("censored", 0)
            summary["break_even_mean_pnl_per_censored_signal"] = censoring_tipping_point(
                summary["net_pnl"], summary["censored_signals"])
    cohorts = defaultdict(list)
    for record in records:
        mechanisms = tuple(sorted({t["cause"] for t in record["trades"]}))
        cohorts[record["scenario"], record["model"], mechanisms].append(record)
    for group in cohorts.values():
        for record in group:
            if record["net_pnl"] <= 1e-8:
                continue
            later_wins = [r for r in group if r["utc_day"] > record["utc_day"]
                          and r.get("saved_book_replay_matches")]
            record["later_matching_win_days"] = sorted({r["utc_day"] for r in later_wins})
            record["later_matching_win_markets"] = sorted({r["market"] for r in later_wins})
    return {"watermark": time.time(), "paper_watermark": state["watermark"],
            "forward_window_capture": coverage,
            "diagnostic_signal_counts": statuses, "paper_trades": actual,
            "diagnostic_scenarios": scenario_summary, "diagnostic_scenarios_by_utc_day": daily_scenarios,
            "same_signal_execution_comparison": execution_buckets,
            "diagnostic_trades": records,
            "scope": "Saved-book replay tests reproduction. Later UTC days test recurrence of the same "
                     "outcome mechanism under the frozen rule. Only prospective net results can test an "
                     "edge. Independent signal totals assume fresh capital for each signal."}


def render_summary(report):
    captured = datetime.fromtimestamp(report["paper_watermark"], timezone.utc)
    lines = ["# Paper trading results", "", f"Paper journal through {captured:%Y-%m-%d %H:%M UTC}.",
             "", "| Closed paper trade | Net P&L | Cause |", "|---|---:|---|"]
    for trade in report["paper_trades"]:
        label = trade["cause"].replace("_", " ")
        lines.append(f"| {trade['model'].title()} · {trade['coin']} {trade['side']} | "
                     f"{trade['pnl']:+.4f} | {label} |")
    if not report["paper_trades"]:
        lines.append("| No closed paper trades | — | — |")
    statuses = report["diagnostic_signal_counts"]
    lines.extend(["", "## Independent signal replays", "",
                  "Each signal starts with fresh paper capital. These totals do not represent a shared portfolio.",
                  "",
                  f"{statuses.get('evaluated', 0)} evaluated, {statuses.get('censored', 0)} excluded for data gaps, "
                  f"{statuses.get('pending', 0)} pending.",
                  "",
                  "| UTC day | Strategy | Fill assumption | Signals | Wins | Losses | Net P&L |",
                  "|---|---|---|---:|---:|---:|---:|"])
    for date, scenarios in sorted(report["diagnostic_scenarios_by_utc_day"].items()):
        for scenario, models in scenarios.items():
            for model, result in models.items():
                lines.append(f"| {date} | {model.title()} | {scenario.title()} | {result['signals']} | "
                             f"{result['positive_signals']} | {result['negative_signals']} | "
                             f"{result['net_pnl']:+.4f} |")
    if not report["diagnostic_scenarios_by_utc_day"]:
        lines.append("| — | — | — | 0 | 0 | 0 | — |")
    lines.extend(["", "[Full trade evidence](trade-outcome-audit.json) · "
                  "[Data validation](forward-data-audit.json)", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--journal", default="data/strategy-forward.sqlite")
    parser.add_argument("--diagnostic", default="data/signal-feasibility-v6.sqlite")
    parser.add_argument("--artifact", default="data/payoff-policy-v1.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--interval", type=float)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare-sell-stop", action="store_true",
                      help="Run the separate, one-time sell-stop diagnostic")
    mode.add_argument("--compare-until-expiry", action="store_true",
                      help="Test whether additional hedge time helps the same signals")
    mode.add_argument("--replay-ledger", action="store_true",
                      help="Replay the frozen paper portfolios into a temporary journal")
    args = parser.parse_args()
    if (args.compare_sell_stop or args.compare_until_expiry or args.replay_ledger) and args.interval is not None:
        parser.error("Comparison and replay modes are one-time diagnostics")
    action, report_name = run, "trade-outcome-audit.json"
    if args.compare_sell_stop:
        action, report_name = sell_stop_comparison, "forward-sell-stop-comparison.json"
    elif args.compare_until_expiry:
        action, report_name = until_expiry_comparison, "forward-hedge-until-expiry.json"
    elif args.replay_ledger:
        action, report_name = replay_ledger, "frozen-ledger-replay.json"
    if args.output is None:
        args.output = Path("reports")/report_name
    if args.interval is not None and args.interval < 1:
        parser.error("--interval must be at least one second")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    inputs = (args.db, args.journal, args.diagnostic, args.artifact)
    if args.output.resolve() in {Path(path).resolve() for path in inputs}:
        parser.error("--output must be separate from audit inputs")
    with exclusive(args.output.with_suffix(".lock")):
        while True:
            try:
                report = action(*inputs)
                temporary = args.output.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
                temporary.replace(args.output)
                if action is run and args.output.name == "trade-outcome-audit.json":
                    summary = args.output.with_suffix(".md")
                    temporary = summary.with_suffix(".md.tmp")
                    temporary.write_text(render_summary(report), encoding="utf-8")
                    temporary.replace(summary)
            except Exception:
                if args.interval is None:
                    raise
                logging.exception("Trade outcome audit failed")
            if args.interval is None:
                return
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
