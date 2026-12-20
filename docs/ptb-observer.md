# Public price endpoint research

The observer queries the public Polymarket crypto price endpoint for matching
15-minute markets. The endpoint was identified through the public
[PTB bot research](https://github.com/zixsorus/5min-15min-PTB-bot).
Its behavior and sampling guarantees remain unverified. The observer stores
received timestamps and raw price fields in a separate SQLite database.
It has no connection to order execution or strategy decisions.

```powershell
.\.runtime\python.exe -m polyreversal.ptb_observer --recent 3
.\.runtime\python.exe -m polyreversal.ptb_observer --audit
```

The supervisor runs the observer every 60 seconds when research is enabled.
HTTP 403 or 429 pauses recurring collection using a local
`ptb-observations.sqlite.blocked.json` marker. Review endpoint access and rate
limits before removing the marker to resume. A 403 was observed during local
diagnostics, so collection is currently paused.
The first audit compared 21 resolved markets and found two mismatches. Both
involved ETH or XRP and differed from published reference openings. The
contract rules specify a Chainlink 60-second TWAP. Endpoint agreement alone
cannot establish exact settlement sampling or timely availability.

Audit counts use the latest eligible completed observation per market.
Opening drift covers all available observations for each compared market.
Published reference openings are retrospective metadata and can be absent.
The endpoint remains research-only until its semantics and timely coverage
are independently verified.
