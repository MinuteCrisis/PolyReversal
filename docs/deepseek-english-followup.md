# DeepSeek English follow-up

DeepSeek reviewed an excerpt in the existing conversation. Its suggestions are hypotheses, not independent verification.

## Recommendations and local assessment

1. Compare taker execution with conservative maker queue assumptions. Credit rebates only when a maker fill is modeled. The simulator already calls `fill_fee` on levels. Actual exchange rounding and queue position require separate verification. A 5-second latency and 50% haircut are illustrative stress assumptions.
2. Estimate time to a hedge using causal features and censored observations. The existing `hedge_survival.py` already estimates competing incidence in two buckets. Evaluate any richer model on fresh chronological data using net P&L per eligible signal and portfolio P&L. A conservative expected-value calculation must use an upper estimate of loss magnitude and account for fill probability and costs.
3. Purge training labels unavailable at the test cutoff. `walkforward.py` already checks resolution availability at selection. Audit other pipelines individually for overlapping label intervals and test on a frozen future window.

DeepSeek's earlier assertion about VWAP fee direction was incorrect for a fixed fee rate before rounding. The fee function is concave in price. Neither this review nor the short paper runs establish profitability.
