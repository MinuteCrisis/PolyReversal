# Targeted validation follow-up

This follow-up preserves the frozen simulator and its risk limits. All results are paper replays. The combined archive and the PolyOrderbooks-only comparison are different experiments.

PolyOrderBooks data is attributed to the [PolyOrderbooks release](https://doi.org/10.5281/zenodo.22084114), licensed CC BY 4.0. The importer pins the source revision and SHA-256. The evidence here contains derived analysis.

## 1. Minimum size and the $25 portfolio

The combined replay selected 2,679 markets and closed two trades, ending at $24.1602676 from $25. The diagnostic reached the minimum-size rejection in 2,179 distinct markets across 98,413 snapshot checks. These are repeated candidate checks, not submitted orders. Earlier gates can prevent reaching the size check.

At the resulting equity, the 20% gross exposure limit is $4.83205352. The sizing denominator is the scheduled target 0.97 plus `fee_rate / 2` of 0.025. The latter bounds the two legs' per-share fees because `p(1-p) <= 0.25` for each leg. Rounding down gives 4.85 shares, below the five-share minimum. At this fee rate and target, the threshold is `5 * 0.995 / 0.20 = $24.875`. Other limits can still block an order above that threshold. With no further trades or external capital, equity stays below the threshold in this replay.

This is an intentional interaction of the gross exposure cap and minimum order size. Rounding up would violate the cap. No risk limit or frozen policy was changed. The normal audit suppresses repeated rejection messages, so the new diagnostic instruments the frozen method in memory and records the reached branch without altering execution. Tests cover the boundary and compare diagnostic output with the frozen implementation. [Sizing evidence](targeted-evidence/sizing-investigation.json)

## 2. Censored observations

Of 247 first-cheap signals, 147 were censored under the existing 15-second maximum-gap rule. The pinned raw release and imported timestamps were compared for every censored path. There were 84 signals with only gaps lacking a raw capture, 31 with only invalid raw pairs, and 32 with both. There were 386 no-capture gaps and 87 invalid-pair gaps. The latter contained 1,253 crossed flags and six missing or duplicate sides. No valid simultaneous raw pair was found inside these gaps.

The gaps were internal only for 132 signals, at the tail only for four, and both for 11. The importer pairs exact timestamps and rejects crossed or incomplete books. No importer omission was identified in the examined gaps, and no liquidity was fabricated. The archive cannot establish why the upstream collector missed a capture or set a crossed flag. The diagnostic uses the same timestamp pairing as the importer. Its checksum check protects the comparison against a different release. [Per-path evidence](targeted-evidence/censor-root-causes.json)

## 3. Why conservative earned more

The PolyOrderbooks-only baseline closed 20 trades for $4.89741575. Conservative closed 19 for $8.05170465. Both ended fully settled, at $29.89741575 and $33.05170465 respectively. The signed bridge is

| Change | P&L effect |
| --- | ---: |
| Ten shared markets | -$2.84035940 |
| Remove ten baseline-only trades, whose net was -$4.99067355 | +$4.99067355 |
| Add nine conservative-only trades | +$1.00397475 |
| Total change | +$3.15428890 |

Among baseline-only trades, five had an observed unfilled entry in the conservative run and five showed both position slots occupied at the first recorded gate. For all nine conservative-only trades, the baseline recorded full position slots at its first gate. Gate observations describe the simulated path and cannot establish a counterfactual fill. Shared-trade quantity changes account for -$0.92463035 using baseline P&L per share; remaining unit economics account for -$1.91572905. This decomposition depends on the chosen baseline ordering.

Single-factor replays ended at $30.5686 with latency alone, $29.2898 with depth alone, and $34.1227 with slippage alone. The joint result reflects path-dependent trade selection and capital allocation. Factor effects need not add. These results do not show that slippage improves real execution.

Independent reconciliation checked each fill's notional and fee, entry and hedge costs, settlement payouts, quantities, exposure limits, and portfolio cash. All passed. Minimum unused per-trade exposure was $0.4499 for baseline and $0.1850 for conservative. No accounting defect was found in these checks. [Trade-by-trade fills](targeted-evidence/conservative-trade-diff.json), [bridge](targeted-evidence/targeted-bridge-summary.json), [risk reconciliation](targeted-evidence/targeted-reconciliation.json), [factor replays](targeted-evidence/execution-factors.json)

## 4. Concentration

Each omission reruns the complete fixed policy with $25 and continuous sizing. HYPE contributed $7.1614 of the baseline $4.8974 and $5.9299 of the conservative $8.0517. XRP contributed $1.6572 and $4.1136 respectively. Omitting HYPE produced -$1.4630 and -$0.9543. Omitting XRP produced +$2.2430 and +$2.4785. HYPE is therefore essential to the positive result in these reruns. XRP alone is not.

Omitting August 21, 22, 23 and 24 respectively gave baseline net results of -$1.8209, +$9.8785, +$7.5481 and +$7.2445. Conservative results were -$0.9884, +$8.7103, +$5.0546 and +$6.0350. Days refer to market start in UTC. Full leave-one-asset and day results are in the [omission evidence](targeted-evidence/leave-one-out.json). These are sensitivity checks on the same short sample. No coin was selected for deployment.

## 5. Independent review

DeepSeek DeepThink reviewed sanitized aggregate findings. It proposed the sizing threshold, signed P&L bridge, timestamp and censor checks, and omission tests. The threshold, bridge and reruns above verify those recommendations. Its suggestion to lower the share minimum was declined because the venue minimum must be respected. Its proposed missingness weighting requires assumptions about the missing-data mechanism that this archive cannot verify. The fee denominator was checked against the per-leg fee formula. No model recommendation changed the frozen policy.

## 6. Paper lifecycle

Added `scripts/start-paper.ps1` for one-command startup after environment setup. An isolated two-cycle test used the wrapper first and the supervisor directly on restart, with a temporary database and separate port. Both exited zero, returned dashboard HTTP 200, and left collector and bot status stopped. Snapshots increased from 98 to 203 across restart. The restarted supervisor passed the persisted-state recovery guard. Paper event records and research reports were produced. The smoke test used public feeds without a reference feed and did not establish long-running feed reliability or trading profitability. Existing services were left running. [Lifecycle evidence](targeted-evidence/isolated-lifecycle.json)

## Reproduce

Run from the project root with the research extras installed and the historical archives and reversal-study report available. The raw release must match the pinned checksum in the importer. The scripts write to ignored `reports/` and open historical databases read-only.

```powershell
python -m pip install -e '.[research]'
python -B -m scripts.investigate_sizing
python -B -m scripts.investigate_censoring
python -B -m scripts.investigate_conservative
python -B -m scripts.reconcile_targeted_trades
python -B -m scripts.summarize_targeted_bridge
python -B -m scripts.investigate_concentration
python -B -m scripts.investigate_execution_factors
python -B -m scripts.smoke_lifecycle
python -B -m unittest discover -s tests
```

The smoke test requires network access and uses a temporary database. It takes roughly one minute. Historical replays can take several minutes. The evidence files are saved results of these runs. No live orders or wallet connections were used. Statistical advantage and live execution remain unproven.

The final local regression run passed 424 tests. The targeted tests cover the minimum-size boundary, frozen-result parity, gap classification, UTC day boundaries and the signed shared-trade decomposition.
