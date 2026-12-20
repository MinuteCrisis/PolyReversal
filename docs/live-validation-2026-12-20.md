# Live-data shadow test, 20 December 2026

Public order-book snapshots were collected from 02:00:50 to 02:20:38 UTC. No orders were submitted and no wallet was connected.

| Measure | Result |
|---|---:|
| Snapshots | 3,788 |
| Markets observed | 14 |
| Markets resolved by the test cutoff | 7 |
| Starting paper equity | $25.00 |
| Ending paper equity | $22.68 |
| Realized paper P&L | -$2.32 |
| Completed trades | 2 |
| Completed hedges | 0 |
| Settled drawdown | $2.32 |

The figures were reconciled after the run using final token payouts and their reported resolution timestamps. The seven later-interval markets were unresolved at the cutoff. Recorded reference-price observations were unavailable, so reference-dependent score inputs were neutral. Simulated execution used sampled depth and configured fees and latency.

The optional drawdown controller produced the same result on this sample. Its scale fell to approximately 54% after the losses. There were no subsequent entries to demonstrate an effect. This sample cannot establish accuracy or profitability.

The test exposed batched book updates and intermittent Gamma connection resets. The collector now processes consecutive sequences in a batch and reconciles labeled final token payouts through the Data API, with Gamma as fallback.

Run `python -m polyreversal.live_validation` for another shadow experiment. Keep collecting independent periods before tuning or enabling a controller for routine use.
