# Historical data quality report

## Inventory

The [timestamp inventory](phase2-data-inventory.json) is a read-only snapshot with cutoff 1797824000. Counts describe recorded observations. No date is certified independent.

| Source | Markets | Snapshots | Market start dates | Use |
|---|---:|---:|---:|---|
| GenSX | 2,318 | 380,591 | 13 | Exploratory sparse books, assumed fees |
| PolyOrderBooks | 265 | 109,273 | 4 | Exploratory displayed depth, gaps and invalid pairs |
| MarketLens crosschecked | 96 | 38,329 | 1 | Crosschecked exploratory path study |
| Kresmion BTC mirrored | 3,092 | 42,933 | 34 | Sparse observations, unsuitable for complete execution |
| Local recorded | 403 resolved at cutoff | 164,991 | 2 | Exploratory paired books and Binance proxy, partial coverage |

Historical market descriptions lack stored Chainlink rule labels and reference series in these databases. The local recorded market descriptions at cutoff identify Chainlink 60-second TWAP. A label alone cannot verify the opening or settlement observation. The local source has 142,945 Binance spot ticks and 76,062 receipt rows. Legacy ticks lack local receipt guarantees. Contract outcome and resolved_at are used for payout availability. The local snapshot count includes partially observed markets and is not a count of independent observations.

## Suitability

The combined archive has 2,679 markets and 523,038 snapshots across 18 observed dates over 72 elapsed calendar days. Gaps are substantial. Its continuous $25 replay can become unable to place a minimum-size order. Resets would change the experiment. Short PolyOrderBooks results are sensitive to coin and date omission. On the targeted first-signal study, 147 of 247 paths were censored under the 15-second gap rule. No valid simultaneous raw pair was found in the examined gaps. Never infer a fill from missing data.

Use recorded bid/ask levels for marketable orders only. Legacy sparse prices cannot establish depth, resting queue position, aggressor direction or atomic execution. The public trade side is not guaranteed to identify an aggressor. Timestamp resolution and feed delays constrain lag estimates. A sampled book can vanish before an order arrives.

## Leakage and validation

The probability study uses one decision per market, at 300 seconds remaining, with an at-or-before quote no more than ten seconds old. Reference features use prior ticks with a five-second age limit. The lag study uses one decision at five minutes elapsed and waits for a later observed book. Both use proxy exchange timestamps. Neither establishes locally available information at the exchange timestamp.

Training and test boundaries in the payoff studies purge labels unavailable at the boundary. Reused archives and model selection remain exploratory. Future evaluation freezes the policy and starts after the cutoff. Simultaneous coins and overlapping intervals are correlated. Group by UTC day or larger blocks for uncertainty estimates. Treat missing reference, incomplete books and censored execution separately. Do not replace missing observations with zero-return fills.

## Commands

~~~powershell
.\.runtime\python.exe -B -m polyreversal.data_inventory --db data/historical-gensx.sqlite data/historical-polyorderbooks-15m.sqlite data/historical-marketlens-crosschecked.sqlite data/historical-kresmion-btc-mirrored.sqlite data/predictor-live.sqlite --cutoff 1797824000 --output reports/phase2-data-inventory.json
.\.runtime\python.exe -B -m polyreversal.sizing_feasibility --db data/predictor-live.sqlite --output reports/sizing-feasibility.json
~~~

The live database continues to change. A later read can differ from the saved inventory even with the same cutoff if records arrive late.

## Execution assumptions

Recorded minimum sizes and fee rates are used where available. Historical fee rates and fill grouping may differ from actual exchange charges. The simulator cannot verify tick rounding, order acceptance, queue position, builder fees or local network delays. Inspect the active market constraints and fee schedule before any future execution assessment. See the [Polymarket order documentation](https://docs.polymarket.com/trading/place-orders) and [market details](https://docs.polymarket.com/market-data/market-details).
