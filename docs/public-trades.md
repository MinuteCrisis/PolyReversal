# Public trade capture

Capture public last-trade events for explicit outcome asset IDs.

```powershell
python -m polyreversal.public_trades --db data/public-trades.sqlite --assets TOKEN_ID_1 TOKEN_ID_2
python -m polyreversal.public_trades --db data/public-trades.sqlite --reconcile data/other-capture.sqlite
```

The SQLite table `public_trade_prints` records the exchange timestamp
in milliseconds and local receipt time separately. Prices and sizes
are decimal strings. The side is the reported WebSocket side. It is
not guaranteed to identify the aggressor. Use receipt time for causal
availability. The subscription is static; update asset IDs for new markets.

The fingerprint includes market, asset, timestamp, price, size, side
and transaction hash when supplied. Identical events can collapse.
Reconnects can leave gaps. Comparing independent captures measures
overlap and discrepancies and cannot prove completeness. Public prints
alone cannot establish queue position or hypothetical maker fills.

Source: [Polymarket Market Channel](https://docs.polymarket.com/api-reference/wss/market).
