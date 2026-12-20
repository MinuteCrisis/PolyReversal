# Accelerated historical screening

The Marketlens sample for BTC 15-minute markets on 2026-06-15 can be replayed locally. Data by [Marketlens](https://marketlens.trade), distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) in its [historical data repository](https://github.com/marketlenstrade/polymarket-historical-data). The importer pins revision `930f7be8eeb99f3991ed387d1c37af67ea2ea24b`.

Install DuckDB in the local environment, then use a fresh database path for each import:

```powershell
python -m pip install duckdb
python -m polyreversal.historical --download --db data/historical-marketlens-fresh.sqlite
python -m polyreversal.predictor --db data/historical-marketlens-fresh.sqlite --walk-forward --train-intervals 18 --validation-intervals 14 --test-intervals 10 --max-gap 120 --execution-max-age 75 --output reports/historical-screen.json
```

The importer reconstructs a sampled book from snapshots and deltas and mirrors the complementary token. Missing removals, sampled observations, inferred liquidity and assumed fees limit execution realism. The default fee rate is 0.05 and may differ from the historical market rate. Importing again into the same database preserves existing snapshots.

The initial replay produced 54 eligible signals, including 26 profitable simulated pairs, 14 unhedged losses and 14 with no executed trade. Walk-forward validation selected no predictor threshold. A stricter timing setting reduced the sample. These results do not establish a profitable strategy.

A larger [minute-snapshot dataset](https://huggingface.co/datasets/Solal9/polymarket-crypto-updown-binary) was also screened. Its sampled BTC quotes and supplied depth failed consistency checks for this use. It should not be used to claim executable returns.

Use historical screening to reject weak ideas quickly, then evaluate frozen rules on fresh chronological observations with realistic execution. Keep the public-data collector running while screening if fresh validation is needed.
