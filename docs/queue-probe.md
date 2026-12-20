# Public-print capture and passive hedge probes

The collector records validated public last-trade events in the
`public_trade_prints` table. Books continue to be collected if print storage
fails. Print capture begins on collector startup and can have gaps during
reconnects or outages. Public side semantics and queue priority remain
unverified. Duplicate fingerprints may collapse identical events.

```powershell
.\.runtime\python.exe -m polyreversal.queue_probe --output reports/queue-probe.json
```

The probe builds hypothetical static passive hedge orders from settled
prearmed paper entries after capture began. It uses a later book, rounds
the limit down to the recorded tick and excludes marketable orders.
It compares both possible interpretations of trade side and queue-ahead
multipliers of 1, 2 and 4. No orders are submitted. The results are
sensitivity scenarios and do not establish actual fills or profitability.
Current probes omit open trades, cancellation dynamics and market impact.
The collector stores books at roughly two-second intervals, limiting
placement-time accuracy. Collect fresh post-capture entries before drawing
conclusions.
