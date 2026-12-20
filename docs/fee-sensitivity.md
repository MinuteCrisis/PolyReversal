# Fee sensitivity

The fixed portfolio evaluator supports `--fee-scenario recorded` (default),
`current_category` and `zero`. The latter two replace fees in memory for
research only. They leave the source database and running bot unchanged.

```powershell
python -m polyreversal.fixed_portfolio_eval --db data/historical-polyorderbooks-15m.sqlite --output reports/fee-sensitivity.json --presets baseline drawdown_control --stresses base conservative --fee-scenario current_category
```

The current-category scenario uses 0.05 for BTC 15-minute Up/Down and 0.01
for other crypto markets, following the [Polymarket fee table](https://docs.polymarket.com/trading/fees).
The exchange's market-specific fee schedule is authoritative. Historical rates
may differ. Zero fees provide an optimistic sensitivity scenario.
