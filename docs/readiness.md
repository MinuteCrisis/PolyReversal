# Local readiness checks

```powershell
python -m polyreversal.readiness --db data/predictor-live.sqlite
python -m polyreversal.market_inventory
```

The first command checks process heartbeats, stop flags, per-asset book
freshness, overdue resolutions and free disk space. Disk space is reported
without imposing a cutoff. The second independently checks current public
Gamma listings, including archived and resolution-in-progress flags.
Both commands are read-only. A healthy result covers the moment of the
check and does not establish 30-day reliability, profitability, account
eligibility or executable fills.

Market status guidance follows the [Polymarket market details](https://docs.polymarket.com/market-data/market-details)
and [trading readiness checks](https://docs.polymarket.com/partners/rfq-trades).
