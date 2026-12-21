"""Build the phase-two comparison from the checked-in evidence only."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT/"docs/phase2-evidence"


def load(name):
    return json.loads((E/(name+".json")).read_text(encoding="utf-8"))


def date(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None


def row(name, quality, classification, evidence, **values):
    base = {"strategy_name": name, "evidence_quality": quality, "classification": classification,
        "evidence": evidence, "historical_period": None, "independent_days": 0,
        "observed_days": None, "eligible_signals": None, "executed_trades": None,
        "rejected_trades": None, "rejection_reasons": None, "win_rate": None,
        "average_winning_trade": None, "average_losing_trade": None, "net_profit": None,
        "average_daily_net_profit": None, "maximum_drawdown": None, "profit_factor": None,
        "total_fees": None, "capital_utilization": None, "excluding_best_crypto": None,
        "conservative_execution": None, "out_of_sample": None, "forward_paper": None,
        "units": "USD unless noted", "limitations": None}
    return {**base, **values}


def build():
    hist = load("continuous-poly-comparison")
    omit = load("leave-one-out")["variants"]
    rows = [row("No trade", "Deterministic accounting benchmark",
        "VALIDATED FOR FURTHER PAPER TESTING", [], executed_trades=0, net_profit=0,
        average_daily_net_profit=0, maximum_drawdown=0, total_fees=0, capital_utilization=0,
        limitations="No-trade benchmark only. No market edge is claimed."),
        row("Original sequential reversal", "Forward paper checkpoint", "REJECTED",
        ["../product-handover.md", "../trading-loss-root-causes.json"],
        historical_period="Forward audit checkpoint in product handover", executed_trades=6,
        win_rate=0, net_profit=-4.97407, maximum_drawdown=4.97407,
        rejection_reasons="No successful hedges; all six first legs settled against entry.",
        forward_paper={"starting": 25, "ending_approx": 20.02593, "trades": 6},
        limitations="Checkpoint is historical. Loss rounded. Independent days unverified.")]
    for name in ("prearmed", "experimental_risk", "loss_sized", "payoff"):
        b, c = hist["portfolios"][name+"/base"], hist["portfolios"][name+"/conservative"]
        coins = b["by_coin"]
        wins = sum(v["wins"] for v in coins.values())
        best = max(coins, key=lambda k: coins[k]["pnl"]) if coins else None
        omission = omit.get("coin:"+str(best)+"/base") if name == "prearmed" else None
        losses = sum(v["losses"] for v in coins.values())
        pf, net = b["profit_factor"], b["realized_net_pnl"]
        gross_loss = net/(pf-1) if pf is not None and pf != 1 else None
        gross_win = pf*gross_loss if gross_loss is not None else net if not losses else None
        rows.append(row(name+" / PolyOrderBooks", "EXPLORATORY, reused archive",
            "PROMISING BUT UNVALIDATED" if name == "prearmed" else "INSUFFICIENT DATA",
            ["continuous-poly-comparison", "leave-one-out"],
            historical_period=[date(hist["start"]), date(hist["end"])],
            observed_days=hist["observed_utc_days"], eligible_signals=hist["eligible_quote_markets"],
            executed_trades=b["closed_trades"], win_rate=wins/b["closed_trades"] if b["closed_trades"] else None,
            net_profit=b["realized_net_pnl"], average_daily_net_profit=b["average_daily_realized_pnl"],
            average_winning_trade=gross_win/wins if wins and gross_win is not None else None,
            average_losing_trade=-gross_loss/losses if losses and gross_loss is not None else None,
            maximum_drawdown=b["max_cost_basis_drawdown"], profit_factor=b["profit_factor"],
            total_fees=b["closed_trade_fees"], excluding_best_crypto={"best": best,
                "attribution_net_without": b["realized_net_pnl"]-coins[best]["pnl"],
                "rerun_net": omission["net"] if omission else None} if best else None,
            conservative_execution={k:c[k] for k in ("realized_net_pnl","closed_trades","max_cost_basis_drawdown")},
            limitations="Quote-eligible markets are not submitted orders. Best-coin exclusion is attribution, not a rerun. Daily denominator includes settlement dates."))
    combined = load("continuous-historical")["portfolios"]["prearmed/base"]
    rows.append(row("Prearmed / combined archive", "EXPLORATORY, sparse continuous ledger", "INSUFFICIENT DATA",
        ["continuous-historical"], historical_period=[date(combined["start"]), date(combined["end"])],
        observed_days=18, executed_trades=combined["closed_trades"], net_profit=combined["realized_net_pnl"],
        average_daily_net_profit=combined["average_daily_realized_pnl"],
        maximum_drawdown=combined["max_cost_basis_drawdown"], profit_factor=combined["profit_factor"],
        total_fees=combined["closed_trade_fees"], limitations="72 elapsed calendar days; 18 observed UTC dates. Sizing lockout after losses."))
    wf = load("payoff-walkforward")["totals"]
    forward = load("payoff-shadow-v1")["models"]["payoff"]
    rows.append(row("Conditional payoff gate", "EXPLORATORY walk-forward and early forward",
        "PROMISING BUT UNVALIDATED", ["payoff-walkforward", "payoff-shadow-v1"],
        executed_trades=wf["base"]["gate_trades"], net_profit=wf["base"]["gate_pnl"],
        conservative_execution={"net_profit":wf["conservative"]["gate_pnl"], "trades":wf["conservative"]["gate_trades"]},
        out_of_sample={"chronological_reused_folds":4, "net_profit":wf["base"]["gate_pnl"]},
        forward_paper=forward, limitations="Four small reused folds, independent $25 per fold. Forward sample is tiny."))
    prob = load("probability-benchmark-phase2")
    rows.append(row("TWAP diffusion probability", "EXPLORATORY paired proxy forecasts",
        "PROMISING BUT UNVALIDATED", ["probability-benchmark-phase2", "twap-entry-live"],
        eligible_signals=prob["forecast"]["count"],
        forecast_metrics={"forecast_brier":prob["forecast"]["brier"], "market_brier":prob["market_mid"]["brier"],
                       "forecast_log_loss":prob["forecast"]["log_loss"], "market_log_loss":prob["market_mid"]["log_loss"]},
        limitations="Paired forecast scores only. No $25 portfolio result for this estimator. Prior isolated gate selected zero."))
    directional = load("directional-portfolio-phase2")["strategies"]
    def portfolio_fields(rule):
        b, c = directional[rule]["base"], directional[rule]["conservative"]
        counts = b["counts"]
        best = max(b["by_coin"], key=b["by_coin"].get) if b["by_coin"] else None
        return {"historical_period":[date(1797736500),date(1797824000)], "observed_days":2,
            "eligible_signals":counts.get("signals",0), "executed_trades":b["closed"],
            "rejected_trades":sum(counts.get(k,0) for k in ("minimum_size","risk_rejected","no_ask","unfilled","minimum_changed")),
            "rejection_reasons":counts, "win_rate":b["wins"]/b["closed"] if b["closed"] else None,
            "average_winning_trade":b["average_win"], "average_losing_trade":b["average_loss"],
            "net_profit":b["realized_pnl"], "average_daily_net_profit":b["realized_pnl"]/2,
            "maximum_drawdown":b["max_cost_basis_drawdown"], "total_fees":b["total_fees"],
            "profit_factor":b["profit_factor"], "capital_utilization":b["capital_utilization"],
            "excluding_best_crypto":{"best":best, "attribution_net_without":b["realized_pnl"]-b["by_coin"][best]} if best else None,
            "conservative_execution":c}
    rows.append(row("TWAP probability directional portfolio", "EXPLORATORY proxy execution", "REJECTED",
        ["directional-portfolio-phase2"], **portfolio_fields("probability"),
        limitations="Fixed two-cent estimated edge, hold to settlement. Distinct decision horizon from paired scoring."))
    lag = load("lag-imbalance-phase2")
    for rule, stats in lag["summary"].items():
        rows.append(row(rule, "EXPLORATORY proxy execution", "REJECTED", ["directional-portfolio-phase2", "lag-imbalance-phase2"],
            **portfolio_fields(rule), isolated_round_trip_diagnostic=stats,
            limitations="Shared $25 hold-to-settlement portfolio. Separate 30s markouts are isolated diagnostics."))
    c = load("complement-ioc-historical-phase2")
    rows.append(row("Complementary IOC", "EXPLORATORY non-atomic replay", "INSUFFICIENT DATA",
        ["complement-ioc-historical-phase2","complement-ioc-phase2"],
        eligible_signals=c["base"]["counts"].get("signals",0), executed_trades=c["base"]["closed"],
        net_profit=c["base"]["realized_pnl"], maximum_drawdown=c["base"]["max_cost_basis_drawdown"],
        conservative_execution=c["conservative"],
        limitations="Two opportunities in short archive, zero in recorded live cutoff. One shared $25 ledger per scenario."))
    trend = load("trend-gate-live")
    rows.append(row("ADX trend gate", "EXPLORATORY isolated", "REJECTED", ["trend-gate-live"],
        eligible_signals=trend["test_signals"], net_profit=trend["gated_pnl"],
        rejection_reasons={"gate_skips":trend["test_signals"]-trend["selected"]},
        units="USD isolated sum", limitations="Baseline also negative; selected count is not a fill count."))
    lead = load("lead-lag-live")
    rows.append(row("Cross-asset lead/lag graph", "EXPLORATORY chronological split", "REJECTED",
        ["lead-lag-live"], eligible_signals=lead["test"],
        out_of_sample=lead["metrics"], limitations="Reused small split; no independent portfolio evidence."))
    hedge = load("settlement-value-hedge-live")
    rows.append(row("Settlement-value hedge", "EXPLORATORY isolated", "REJECTED",
        ["settlement-value-hedge-live"], eligible_signals=hedge["test"],
        net_profit=hedge["policies"]["value"]["pnl_per_share_sum"],
        units="Sum of per-share P&L across isolated paths",
        limitations="Value gate vetoed first quotes; fixed hedge had less negative result."))
    for threshold, result in load("entry-rule-comparison")["results"].items():
        rows.append(row("Entry threshold "+threshold, "EXPLORATORY reused archive", "INSUFFICIENT DATA",
            ["entry-rule-comparison"], historical_period=[date(result["start"]), date(result["end"])],
            executed_trades=result["closed_trades"], net_profit=result["realized_net_pnl"],
            average_daily_net_profit=result["average_daily_realized_pnl"],
            maximum_drawdown=result["max_cost_basis_drawdown"], profit_factor=result["profit_factor"],
            total_fees=result["closed_trade_fees"], limitations="Thresholds selected on reused data."))
    rebound = load("rebound-entry")
    for threshold, result in rebound["rules"].items():
        rows.append(row("Rebound confirmation "+threshold, "EXPLORATORY isolated paths", "REJECTED",
            ["rebound-entry"], eligible_signals=rebound["eligible"], net_profit=result["net_pnl"],
            rejection_reasons=result["outcomes"], units="USD isolated sum",
            limitations="Incomplete paths censored; no shared portfolio."))
    families = {
        "adaptive-hedge": "Scheduled hedge relaxation", "adverse-stress": "Adverse execution stress",
        "capacity-study": "Portfolio capacity", "daily-exposure-budget": "Daily exposure budget",
        "exit-grid-study": "Bid-stop and wait grid", "exit-state-study": "Fitted exit state policy",
        "exposure-cap-experiment": "Smaller exposure and single position", "hedge-window-experiment": "Hedge wait windows",
        "loss-probability-research": "Loss probability", "loss-risk-gate": "Loss risk gate",
        "neighbour-return": "Neighbour return", "net-return-regression": "Net return regression",
        "pair-recovery-study": "Single-leg recovery", "pair-target-study": "Pair target comparison",
        "prearmed-entry-calibration": "Prearmed entry calibration", "prearmed-sell-stop": "Prearmed sell stop",
        "stopping-dp": "Finite-horizon stopping", "target-selection": "Learned target selection",
        "reversal-predictor": "Reversal classifier", "entry-stopping": "First-entry stopping",
        "market-rank-study": "Market ranking", "book-barrier-gate": "Book barrier gate",
        "sequential-reversal-research": "Sequential reversal model", "walkforward": "Walk-forward policy selection",
        "plan-grid": "Original parameter grid", "technical-indicators": "Technical indicators",
        "maker-queue": "Passive queue probe", "fee-sensitivity": "Fee sensitivity",
        "hedge-stage-review": "Hedge-stage exit", "hedge-latency": "Standing versus reactive hedge",
        "reversal-graph-audit": "Retry entry", "grid-replay": "Grid-constrained replay"}
    findings = {
        "exit-grid-study": "Conservative early and middle blocks lost money.",
        "hedge-window-experiment": "Five waiting windows failed to establish a transferable advantage.",
        "pair-recovery-study": "Hold, sell and hedge recovery all lost in the cited stress sample.",
        "pair-target-study": "All tested targets lost on the initial six-hour sample.",
        "prearmed-entry-calibration": "The selected test signals lost $1.98; unfiltered lost $3.08.",
        "prearmed-sell-stop": "Reused test blocks remained negative.",
        "target-selection": "The selector and fixed targets lost on the cited recorded sample.",
        "entry-stopping": "Isolated stopping underperformed first entry on the initial archive test.",
        "market-rank-study": "No consistent improvement in the captured history.",
        "book-barrier-gate": "The gate selected no test signals.",
        "sequential-reversal-research": "Historical-to-recorded transfer failed on the initial sample.",
        "hedge-stage-review": "Tested exits underperformed the baseline under the cited stress.",
        "hedge-latency": "Both variants lost across the recorded blocks and stresses.",
    }
    for document, name in families.items():
        rows.append(row(name, "Prior research, exploratory", "REJECTED" if document in findings else "INSUFFICIENT DATA",
            ["../"+document+".md"], limitations=findings.get(document,
            "See linked study for its specific sample, assumptions and results. No independent edge verified.")))
    for filename, candidate in (("prearmed-hedge-shadow", "prearmed"),
            ("prearmed-budget-shadow", "prearmed_budget"), ("daily-budget-shadow", "guarded"),
            ("adaptive-hedge-shadow", "adaptive"), ("prearmed-sell-stop-shadow", "prearmed_sell_stop")):
        shadow = load(filename)
        rows.append(row(filename, "Early frozen paper shadow", "INSUFFICIENT DATA", [filename],
            historical_period=[date(shadow["start"]),date(shadow["watermark"])],
            forward_paper=shadow["models"][candidate],
            limitations="Early paper snapshot. Policies and start times differ across shadow reports."))
    return {"schema_version":1, "units_note":"Null means unavailable or not applicable. Independent days require untouched evidence. "
            "Rows with isolated units cannot be compared directly to portfolio returns.",
            "strategies":rows}


if __name__ == "__main__":
    (ROOT/"docs/strategy-comparison.json").write_text(json.dumps(build(), indent=2, allow_nan=False)+"\n", encoding="utf-8")
