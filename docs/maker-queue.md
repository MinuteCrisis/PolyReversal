# Passive queue research

The simulator consumes the `public_trade_prints` SQLite table read-only.
It accepts a JSON list of hypothetical orders with `id`, `market`,
`asset_id`, `side` (BUY or SELL), `price`, `size`,
`displayed_ahead`, `placed_ms` and `expires_ms`. All timestamps are
milliseconds. Queue depth must be observed at placement time.

```powershell
python -m polyreversal.maker_queue --db data/predictor-live.sqlite --orders hypothetical-orders.json --output reports/maker-queue.json
```

By default, no fills are inferred. The public stream's side field has not
been verified as aggressor direction. Use `--side-is-aggressor` only
as an explicit scenario assumption or after independent verification.
The default queue multiplier is two. Eligible opposing prints consume
queue ahead before filling hypothetical quantity at the limit price.
The simulator ignores cancellations, hidden liquidity, priority changes,
and market impact. It allows one active order per asset, deduplicates
print IDs and requires exchange time after placement and receipt before
expiry. Missing prints and collapsed identical events can distort results.

This estimates hypothetical fills only. It does not place orders, measure
profitability, or model adverse selection, maker rebates or settlement.

## Executable markouts

```powershell
python -m polyreversal.maker_markout --db data/predictor-live.sqlite --orders hypothetical-orders.json --output reports/maker-markout.json
```

The same queue assumptions apply, including the opt-in
`--side-is-aggressor` scenario. Each hypothetical fill is marked against
the first recorded book at or after 5, 30 and 60 seconds from its local
receipt, within a default three-second tolerance. Longs use bids and shorts
use asks, consuming displayed depth and subtracting the exit taker fee.
Missing books and insufficient depth are counted separately and excluded
from net markout. Use `--horizons` and `--tolerance` to change the windows.
Independent marks can reuse the same depth and do not model impact,
latency, entry fees or rebates. Markout is a diagnostic of adverse selection,
not a realized portfolio return.
Use `--prints-db path-to-capture.sqlite` when trade capture is stored separately.
