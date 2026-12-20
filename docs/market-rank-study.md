# Cross-market ranking

`python -m polyreversal.market_rank_study --db data/predictor-live.sqlite --output reports/market-rank-live.json`

The study ranks currently eligible quotes by distance to the hedge target,
then displayed depth. It uses only observations at or before the decision,
with a five-second freshness limit. It compares top-one and top-two selection
with the original policy under shared portfolio capital and two execution
scenarios.

The captured history showed no consistent improvement. The ranking can include
markets already traded, and its recent-quote state resets at hourly replay
boundaries. This limits the comparison. No running policy was changed.
