# Cross-asset lead/lag experiment

Install the research extras and run:

```powershell
python -m pip install -e ".[research]"
python -m polyreversal.lead_lag --db data/predictor-live.sqlite --cache data/sequential-live-v4-cross.jsonl --output reports/lead-lag-live.json
```

The graph estimates lagged correlations using only past reference ticks
available at each 15-minute boundary. It uses one lag per leader and rejects
stale observations. The comparison uses the first signal per market and purges
training labels unavailable at the chronological cutoff. Both models use the
same fixed probability threshold of 0.5 for the reported simulated return.

The initial 48/32 train/test split gave Brier scores of 0.205 for the fixed
cross features and 0.219 for the graph. The graph also had lower simulated
P&L per eligible signal. This small, correlated sample does not support
promotion. The data source defaults to Binance spot, a settlement proxy.
