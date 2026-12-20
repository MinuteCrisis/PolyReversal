# Sequential reversal research

The sequential policy evaluates the first eligible quote in each 30-second bucket and can wait for a later setup. Features use trailing observations only. The model weights each market equally during training, since repeated decisions within a market are correlated.

Feature families cover order-book shape, reference price distance and realized volatility, a simplified first-passage estimate, and as-of returns from other recorded assets. The first-passage estimate assumes Brownian motion and an approximate binary price barrier. It does not model execution or guarantee a reversal.

Research compares the first qualifying decision per market with the first-entry baseline. Chronological splits require training labels to be available at the cutoff. Validation selects model families and thresholds. Bootstrap intervals resample whole 15-minute intervals.

```powershell
python -m polyreversal.sequential_research --db data/predictor-live.sqlite --cache data/sequence-new.jsonl --output reports/sequence-build.json --max-gap 15 --execution-max-age 15 --cross-asset --build-only
python -m polyreversal.sequence_audit --cache data/sequence-new.jsonl --output reports/sequence-audit.json
python -m polyreversal.sequential_live_eval --cache data/sequence-new.jsonl --output reports/sequence-walk.json
python -m polyreversal.entry_grid --db data/predictor-live.sqlite --output reports/entry-grid-new.json
```

Use a fresh cache path when collecting new data or changing settings. Historical replay uses inferred liquidity and can substantially overstate performance. The historical-to-recorded transfer test failed on the initial sample.

The frozen sequence and entry experiments in `data/frozen-sequence-v1.json` and `data/frozen-entry-v1.json` are research-only. Their forward start is after the freeze timestamp. The monitor evaluates subsequent settled markets and writes reports under `reports/sequence-monitor`. The simulator accepts a sequence artifact through its `sequence` argument for complete-history shadow replays. No live order execution is enabled.

The initial threshold grid found more successful pairs with a 0.30 entry and 0.90 pair target in a small later block. Both policies lost money in that block. The target allows a smaller margin per pair, and the result requires independent forward confirmation.
