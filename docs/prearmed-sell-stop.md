# Prearmed sell-stop candidate

The new paper candidate keeps the prearmed daily-budget policy and sells
unhedged shares after a bid of 10 cents or less, or after 180 seconds.
It uses the original simulated latency and depth accounting. A stop
can trigger immediately for entries below 10 cents, and a sale can fail
to fill. Losses can still exceed expectations.

The historical comparison is reproducible with

```powershell
python -m polyreversal.risk_exit_study --db data/predictor-live.sqlite --output reports/risk-exit-live.json
```

The sell-stop variant reduced losses relative to holding in all three
chronological blocks under both base and conservative execution. All
blocks remained negative. These reused results are exploratory.

The supervisor runs the candidate in an independent $25 paper portfolio.
The frozen manifest is `data/forward-prearmed-sell-stop-v1.json`. Its
30-day future window must finish before evaluation.

```powershell
python -m polyreversal.prearmed_sell_stop_forward evaluate --manifest data/forward-prearmed-sell-stop-v1.json
```

The dashboard and P&L report include the new shadow. The wrapper verifies
the underlying prearmed-budget source hash. No live orders are submitted.
