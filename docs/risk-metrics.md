# Portfolio risk diagnostics

Run `python -m polyreversal.risk_metrics --input portfolio-risk.json`.

For a saved paper portfolio, run
`python -m polyreversal.risk_metrics --db data/predictor-live.sqlite --policy baseline`.
This opens SQLite read-only and uses the bot's saved reporting window.
Exposure estimates use initial acquisition costs until completion and current
costs for open positions. They omit timing of partial sales and hedges.

The input contains `start` and `end` Unix timestamps, `trades` as
timestamp and realized dollar P&L pairs, and optional `intervals` as
start, end and capital-at-risk dollar triples. Supply actual exposure
intervals, including unhedged positions, to measure utilization.

The bootstrap resamples UTC daily dollar P&L with replacement for 30
days and reports the fraction of paths hitting the configured floor
(default $5 from $25). It requires at least five calendar days and
includes zero-trade days. This scenario estimate assumes independent,
stationary daily results and fixed dollar P&L. It does not model
intraday ruin, compounding, or regime changes. Collect longer samples
and stress execution assumptions before interpreting the estimate.
