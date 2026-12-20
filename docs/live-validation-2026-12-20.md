# Live-data shadow test, 20 December 2026

Public order-book snapshots were collected from 02:00:50 to 02:20:38 UTC. No orders were submitted and no wallet was connected.

| Measure | Result |
|---|---:|
| Snapshots | 3,788 |
| Markets observed | 14 |
| Markets resolved by the test cutoff | 7 |
| Markets resolved after reconciliation | 14 |
| Starting paper equity | $25.00 |
| Ending paper equity | $22.68 |
| Realized paper P&L | -$2.32 |
| Completed trades | 2 |
| Completed hedges | 0 |
| Settled drawdown | $2.32 |

The figures were reconciled after the run using final token payouts and their reported resolution timestamps. Seven later-interval markets resolved after the cutoff. Replaying the full recorded window after all outcomes settled produced the same $22.68 ending equity. Recorded reference-price observations were unavailable, so reference-dependent score inputs were neutral. Simulated execution used sampled depth and configured fees and latency.

The optional drawdown controller produced the same result on this sample. Its scale fell to approximately 54% after the losses. There were no subsequent entries to demonstrate an effect. This sample cannot establish accuracy or profitability.

The test exposed batched book updates and intermittent Gamma connection resets. The collector now processes consecutive sequences in a batch and reconciles labeled final token payouts through the Data API, with Gamma as fallback.

Run `python -m polyreversal.live_validation` for another shadow experiment. Keep collecting independent periods before tuning or enabling a controller for routine use.

## Ongoing 30-day campaign

A local public-feed campaign started at 02:32 UTC. At approximately 03:03 UTC it had collected 5,551 snapshots across 21 markets, with 14 resolved. The collector experienced interruptions and discovery errors, including during setup. Audit the recorded snapshot gaps before interpreting results. Binance spot reference coverage is partial and serves as a proxy for the market's resolution feed.

At the same checkpoint, simulated equity from $25 was $33.99 for the baseline, $27.81 for the 0.60 score gate, $25.00 for the 0.75 gate, and $27.81 for the 0.60 gate with drawdown control. The baseline had two open positions carried at cost. A full replay matched all four saved portfolio results. These early figures are exploratory, with only seven completed baseline trades and two completed 0.60-gate trades. Execution is simulated using sampled books, configured fees and latency. No orders were submitted.

Use `python -m polyreversal.campaign --status` and `--audit` to inspect current results. The campaign requires the computer and network to remain available. Review the final results and data gaps after the collection period.

## Execution sensitivity

At 03:04 UTC, a read-only replay of 5,887 live snapshots produced the following paper equity from $25.

| Assumption | Equity |
|---|---:|
| Baseline, 1-second delay | $33.99 |
| 3-second delay | $29.69 |
| 5-second delay | $30.23 |
| Half displayed depth | $32.89 |
| Quarter displayed depth | $28.16 |
| 3-second delay and half depth | $28.74 |

All scenarios had open positions carried at cost. These results demonstrate sensitivity to execution assumptions and are too small to establish an edge. Delays are applied to sampled observations, so actual fills may differ substantially.

Run `python -m polyreversal.stress` for a chunked replay of the campaign, or add `--hours 1` to start a fresh portfolio on the latest hour. The database is opened read-only.

## Coverage audit

Run `python -m polyreversal.quality` to measure time coverage per coin, including gaps at interval boundaries and missing candidate intervals. The default audit holds each observation for at most five seconds. Reference coverage uses the same assumption and indicates availability of a recorded reference. Candidate intervals assume continuous market availability, which should be checked against listings.

At approximately 03:17 UTC, the audit estimated 92% book coverage for BTC and 66% reference coverage. Reference coverage varied by coin. The reported coverage is a sampling estimate. Review individual gaps and source suitability before drawing conclusions.
