# Payoff gate research

The gate estimates net dollar payoff using shrinkage across hedge-gap, remaining-time and asset groups. It uses first-signal prearmed paper outcomes. Thresholds are selected on earlier validation data, with abstention included as a choice.

Run `python -m polyreversal.payoff_walkforward --hours 24 --as-of 1797771986.164605 --output reports/payoff-walkforward.json` to reproduce the walk-forward study. The initial 32/12/12 and 20/8/8 interval settings had insufficient history. The reported 12/4/4 settings give four small test folds. Each fold starts at $25 and totals sum independent P&Ls.

The single holdout portfolio study returned +$1.60 with the gate and -$1.85 without it. In the four walk-forward folds the gate made only two base-case trades, earning +$1.07 in total versus -$3.96 for the baseline. Three folds abstained completely. Conservative execution produced +$0.60 from one gate trade versus -$5.00 for the baseline.

The results are exploratory, use complete eligible markets and assumed fills, and have very low trade counts. The gate remains research-only. Fresh forward observations and execution validation are needed before considering promotion.

## Forward paper comparison

`python -m polyreversal.payoff_shadow freeze` creates a new, non-overwriting policy artifact from historical observations. `python -m polyreversal.payoff_shadow run --interval 60` compares it with the prearmed baseline on new markets only. Both start at $25. State is stored in `data/payoff-shadow-v1.sqlite` and the current summary in `reports/payoff-shadow-v1.json`.

The runner reads the source database in read-only mode. Changes to the artifact, implementation or source configuration invalidate the existing evaluation. Use a new artifact and state for a new policy. The runner performs paper simulation only and does not submit orders. The initial artifact used 140 training and 38 validation signals with a $0 estimated-payoff threshold.

`python -m polyreversal.payoff_forward_audit --interval 60` writes a separate read-only audit every minute to `reports/payoff-forward-audit.json`. It checks portfolio accounting, records first-signal estimates and desirable price swings, and backtracks closed losses using data available at the shadow watermark. Loss causes are hypotheses based on recorded books.
