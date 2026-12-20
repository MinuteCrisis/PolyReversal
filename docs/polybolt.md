# Reference feed

The optional Chainlink feed uses the authenticated PolyBolt socket. Configure
`POLY_API_KEY`, `POLY_API_SECRET`, `POLY_API_PASSPHRASE` and
`CHAINLINK_API_KEY` in the environment. Keep these credentials private.
The subscription requests 60-second `price.crypto.twap` with the Chainlink
provider. It stores verified live updates under `chainlink_twap`. Sequence
gaps trigger reconnection. Snapshots are currently skipped to avoid treating
historical points as observations received earlier.

`price.crypto` is a reference spot series. `price.crypto.twap` is a
60-second time-weighted series. Binance spot is a separate USDT proxy.
Verify each market's resolution rules before using any series as its reference.
The feed does not independently establish the contract's opening price.
Authenticated connectivity has not been tested without credentials.

Sources: [PolyBolt overview](https://docs.polymarket.com/api-reference/live-data/overview),
[migration guide](https://docs.polymarket.com/migrate/rtds-to-polybolt).

To verify connectivity without placing orders, configure the credentials
privately in the process environment and run

```powershell
python -m polyreversal.reference_probe --seconds 30
```

The probe reports whether fresh Chainlink TWAP updates arrived for each
configured asset. Missing credentials or incomplete updates produce exit code
2. It never prints credential values. Authenticated connectivity remains
unverified until the probe succeeds with authorized credentials.

On reconnect, the optional collector stores verified Chainlink TWAP snapshot
points with their local receipt time. Reference lookup excludes points that
had not arrived by the decision timestamp. This can recover a recent opening
after a reconnect. The nearest prior point must still be within five seconds
of the opening. Snapshot data does not prove the exact contract opening.
Authenticated end-to-end connectivity remains unverified.

Gamma opening metadata is also captured when the event publishes priceToBeat
and the matching market explicitly specifies a 60-second TWAP. The streaming
collector retries missing metadata every 30 seconds. Gamma may publish this
only after settlement, so it may be unavailable for live decisions. Its
receipt time is retained. A current Chainlink TWAP observation is still
required to use the anchor. No historical decision is rewritten.
