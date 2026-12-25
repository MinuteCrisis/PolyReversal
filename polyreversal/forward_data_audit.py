"""Validate source observations and externally cross-check settled paper losses."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from .feasibility_monitor import coverage, independent_replay
from .models import Snapshot, fill_fee
from .payoff_gate_study import predict, selected
from .payoff_shadow import connect_source
from .simulator import Config


def identity_checks(market, ts, snapshot, metadata):
    labels = (snapshot.market, snapshot.coin, snapshot.ts, snapshot.start, snapshot.end)
    expected = (market, metadata["coin"], ts, metadata["start"], metadata["end"])
    return labels == expected


def check_fill(source, market, fill, metadata):
    row = source.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                         (market, fill["ts"])).fetchone()
    if row is None:
        return {"status": "missing_snapshot"}
    snapshot = Snapshot.parse(json.loads(row[0]))
    book = snapshot.book(fill["side"])
    levels = book.asks if fill["action"] == "buy" else book.bids
    offered, executed = Counter(), Counter()
    for level in levels:
        offered[level.price] += level.size
    for price, quantity in fill["levels"]:
        executed[price] += quantity
    checks = {
        "market_and_timestamp": identity_checks(market, fill["ts"], snapshot, metadata),
        "recorded_depth": all(quantity <= offered[price]+1e-7 for price, quantity in executed.items()),
        "quantity": abs(sum(executed.values())-fill["quantity"]) < 1e-7,
        "notional": abs(sum(p*q for p, q in executed.items())-fill["notional"]) < 1e-7,
        "fee": abs(fill_fee(fill["levels"], snapshot.fee_rate)-fill["fee"]) < 1e-7,
    }
    return {"status": "passed" if all(checks.values()) else "failed", "checks": checks,
            "reference_source": snapshot.reference_source,
            "market_resolution_reference": "chainlink_twap"
            if "chainlink" in metadata.get("rules", "").lower() and "twap" in metadata.get("rules", "").lower()
            else None}


def gamma_get(url):
    with urlopen(Request(url, headers={"User-Agent": "PolyReversal paper-data audit"}), timeout=6) as response:
        return json.load(response)


def gamma_outcome(metadata):
    slug = quote(metadata["slug"], safe="")
    url = "https://gamma-api.polymarket.com/markets/slug/" + slug
    try:
        try:
            row = gamma_get(url)
        except OSError:
            url = "https://gamma-api.polymarket.com/events?slug=" + slug
            rows = [market for event in gamma_get(url) for market in event.get("markets", [])
                    if market.get("slug") == metadata["slug"]]
            if len(rows) != 1:
                return {"status": "market_unavailable", "url": url}
            row = rows[0]
        labels = json.loads(row["outcomes"]) if isinstance(row["outcomes"], str) else row["outcomes"]
        raw_prices = row["outcomePrices"]
        prices = list(map(float, json.loads(raw_prices) if isinstance(raw_prices, str) else raw_prices))
        if row["conditionId"].lower() != metadata["market"].lower():
            return {"status": "market_id_mismatch", "url": url}
        if row["closed"] is not True or sorted(prices) != [0., 1.] or (
                sorted(label.upper() for label in labels) != ["DOWN", "UP"]):
            return {"status": "no_final_binary_payout", "url": url}
        checks = {}
        if "up_id" in metadata and "down_id" in metadata:
            raw_ids = row.get("clobTokenIds")
            ids = json.loads(raw_ids) if isinstance(raw_ids, str) else raw_ids
            if not isinstance(ids, list) or len(ids) != 2:
                return {"status": "token_ids_unavailable", "url": url}
            authoritative = {label.upper(): str(token_id) for label, token_id in zip(labels, ids)}
            checks["token_mapping"] = authoritative == {
                "UP": str(metadata["up_id"]), "DOWN": str(metadata["down_id"]),
            }
            if not checks["token_mapping"]:
                return {"status": "token_mapping_mismatch", "url": url}
        if "end" in metadata and row.get("endDate"):
            end = datetime.fromisoformat(row["endDate"].replace("Z", "+00:00"))
            checks["contract_end"] = end.tzinfo is not None and abs(end.timestamp()-metadata["end"]) < 1
            if not checks["contract_end"]:
                return {"status": "contract_end_mismatch", "url": url}
        return {"status": "verified", "outcome": labels[prices.index(1)].upper(), "url": url,
                "checks": checks}
    except (OSError, KeyError, ValueError, TypeError) as exc:
        return {"status": "unavailable", "error": str(exc), "url": url}


def cross_check_settlements(markets, fetch=gamma_outcome):
    records = []
    with ThreadPoolExecutor(max_workers=4) as workers:
        observations = workers.map(fetch, (meta for meta, _, _ in markets.values()))
        for (market, (meta, outcome, recorded_by)), evidence in zip(markets.items(), observations):
            evidence = evidence.copy()
            if evidence["status"] == "verified":
                evidence["agrees_with_local"] = evidence["outcome"] == outcome
                if not evidence["agrees_with_local"]:
                    evidence["status"] = "outcome_mismatch"
            records.append({"market": market, "slug": meta["slug"], "local_outcome": outcome,
                            "recorded_by": sorted(recorded_by), **evidence})
    return records


def reference_sensitivity(source, journal, diagnostic, artifact):
    """Remove reference fields in memory and compare with the frozen journal."""
    policy = json.loads(Path(artifact).read_text(encoding="utf-8"))
    config = Config(**policy["config"])
    gate = {key: policy[key] for key in ("model", "threshold")}
    counts = Counter()
    differences = []
    with closing(connect_source(source)) as src, closing(connect_source(journal)) as ledger, \
            closing(connect_source(diagnostic)) as diag:
        for db in (src, ledger, diag):
            db.execute("BEGIN")
        state = json.loads(ledger.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])
        start, end = state["start"], state["watermark"]
        captured = dict(src.execute(
            "SELECT source,count(*) FROM reference_receipts WHERE ts>=? AND received<=? GROUP BY source",
            (start, end)))
        openings = dict(src.execute(
            "SELECT source,count(*) FROM reference_openings WHERE start>=? AND observed<=? GROUP BY source",
            (start, end)))
        for market, payload in ledger.execute("SELECT market,payload FROM signals"):
            signal = json.loads(payload)
            stripped = {**signal["features"], "reference_distance": 0., "reference_missing": 1.,
                        "reference_velocity": 0.}
            estimate = predict(gate["model"], {"coin": signal["coin"], "features": stripped})
            counts["journal_signals"] += 1
            if abs(estimate-signal["payoff_estimate"]) > 1e-9 or (
                    selected(None, estimate, gate["threshold"]) != signal["payoff_policy_accepts"]):
                differences.append({"market": market, "check": "first_signal_gate_estimate_or_decision"})
        for market, ts, raw in diag.execute(
                "SELECT market,signal_ts,payload FROM diagnostics WHERE status='evaluated'"):
            signal = json.loads(raw)
            close = src.execute("SELECT json_extract(payload,'$.end') FROM markets WHERE id=?",
                                (market,)).fetchone()[0]
            rows = src.execute(
                "SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<? ORDER BY ts",
                (market, max(start, ts-60), close))
            history = [replace(Snapshot.parse(json.loads(row)), underlying=None, opening=None,
                               reference_source=None) for (row,) in rows]
            as_of = max(signal["resolved_at"], close+config.settlement_delay)+1
            counts["evaluated_signals"] += 1
            for scenario in ("base", "conservative"):
                replay = independent_replay(history, signal["outcome"], as_of, config, gate,
                                            scenario == "conservative",
                                            signal["signal"]["payoff_policy_accepts"])
                for model, result in replay.items():
                    counts["replay_results"] += 1
                    stored = signal[scenario][model]
                    if (result["trades"], result["events"]) != (stored["trades"], stored["events"]):
                        differences.append({"market": market, "model": model, "scenario": scenario,
                                            "check": "trade_or_execution_event_changed",
                                            "stored_pnl": stored["net_pnl"], "ablated_pnl": result["net_pnl"]})
    return {"paper_watermark": end, "receipt_counts": captured, "opening_counts": openings,
            "counts": counts, "differences": differences,
            "scope": "Ablation on identical saved books. It does not synthesize missing TWAP samples. "
                     "A Chainlink substitution requires contemporaneous receipts."}


def run(source, paper, diagnostic, check_remote=False, remote_since=None):
    result = {"diagnostic_inputs": Counter(), "settled_paper_trades": [], "issues": []}
    remote_markets = {}
    with closing(connect_source(source)) as src, closing(connect_source(paper)) as ledger, \
            closing(connect_source(diagnostic)) as diag:
        for db in (src, ledger, diag):
            db.execute("BEGIN")
        start = json.loads(ledger.execute("SELECT payload FROM state WHERE id=1").fetchone()[0])["start"]
        for market, ts, status, raw in diag.execute("SELECT market,signal_ts,status,payload FROM diagnostics"):
            counts = result["diagnostic_inputs"]
            counts[status] += 1
            if status != "evaluated":
                continue
            meta_raw, outcome, resolved = src.execute(
                "SELECT payload,outcome,resolved_at FROM markets WHERE id=?", (market,)).fetchone()
            meta = json.loads(meta_raw)
            payload = json.loads(raw)
            if check_remote and (remote_since is None or ts >= remote_since):
                remote_markets[market] = (meta, outcome, {"independent_signal"})
            errors = []
            if payload["outcome"] != outcome or payload["resolved_at"] != resolved or resolved < meta["end"]:
                errors.append("settlement_metadata_mismatch")
            if not ledger.execute("SELECT 1 FROM signals WHERE market=? AND ts=?", (market, ts)).fetchone():
                errors.append("signal_journal_mismatch")
            history = []
            for stamp, book in src.execute("SELECT ts,payload FROM snapshots WHERE market=? AND ts>=? AND ts<? ORDER BY ts",
                                           (market, max(start, ts-60), meta["end"])):
                try:
                    snapshot = Snapshot.parse(json.loads(book))
                except (ValueError, KeyError, TypeError):
                    counts["invalid_snapshot_rows"] += 1
                    continue
                counts["parsed_snapshot_rows"] += 1
                if not identity_checks(market, stamp, snapshot, meta):
                    counts["snapshot_identity_mismatches"] += 1
                counts["crossed_snapshot_rows"] += any(
                    b.asks and b.bids and b.bids[0].price > b.asks[0].price+1e-8
                    for b in (snapshot.up, snapshot.down))
                counts["proxy_reference_rows"] += snapshot.reference_source == "binance_spot"
                counts["missing_reference_rows"] += snapshot.reference_source is None
                history.append(snapshot)
            if not coverage(history, ts, meta["end"])["complete"]:
                errors.append("claimed_complete_but_has_gap")
            if errors:
                result["issues"].append({"market": market, "errors": errors})
        for model, market, raw in ledger.execute("SELECT model,market,payload FROM closed ORDER BY ts,market"):
            trade = json.loads(raw)
            meta_raw, outcome = src.execute("SELECT payload,outcome FROM markets WHERE id=?", (market,)).fetchone()
            meta = json.loads(meta_raw)
            result["settled_paper_trades"].append({
                "market": market, "coin": trade["coin"], "model": model, "local_outcome": outcome,
                "fill_evidence": [check_fill(src, market, fill, meta) for fill in trade["fills"]],
            })
            remote_markets.setdefault(market, (meta, outcome, set()))[2].add("paper_portfolio")
    if check_remote:
        records = cross_check_settlements(remote_markets)
        remote = {row["market"]: row for row in records}
        result["external_settlements"] = records
        result["external_settlement_counts"] = dict(Counter(row["status"] for row in records))
        result["external_checked_at_utc"] = datetime.now(timezone.utc).isoformat()
        result["issues"].extend({"market": row["market"], "errors": [row["status"]]}
                                for row in records if row["status"].endswith("_mismatch"))
        for trade in result["settled_paper_trades"]:
            trade["external_settlement"] = remote[trade["market"]]
        result["remote_signal_cutoff"] = remote_since
    result["scope"] = ("Local checks validate saved data structure, timestamps, coverage and recorded fills. "
                       "Remote checks cover evaluated independent signals and settled paper markets. "
                       "Reference proxies and raw quote gaps "
                       "limit validation of predictor inputs and historical execution.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--journal", default="data/strategy-forward.sqlite")
    parser.add_argument("--diagnostic", default="data/signal-feasibility-v6.sqlite")
    parser.add_argument("--check-remote", action="store_true")
    parser.add_argument("--remote-since", type=float, help="Earliest diagnostic signal timestamp to query")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--reference-sensitivity", action="store_true")
    parser.add_argument("--artifact", default="data/payoff-policy-v1.json")
    args = parser.parse_args()
    if args.reference_sensitivity and args.check_remote:
        parser.error("Use separate runs for reference ablation and remote settlement validation")
    if args.remote_since is not None and not args.check_remote:
        parser.error("--remote-since requires --check-remote")
    if args.output is None:
        name = "forward-reference-sensitivity.json" if args.reference_sensitivity else "forward-data-audit.json"
        args.output = Path("reports")/name
    if args.output.resolve() in {Path(p).resolve() for p in (args.db, args.journal, args.diagnostic, args.artifact)}:
        parser.error("--output must be separate from audit inputs")
    if args.reference_sensitivity:
        result = reference_sensitivity(args.db, args.journal, args.diagnostic, args.artifact)
    else:
        result = run(args.db, args.journal, args.diagnostic, args.check_remote, args.remote_since)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
