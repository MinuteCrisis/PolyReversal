# Reference price audit

Current inspected 15-minute contracts specify Chainlink 60-second TWAP at
both the start and end. The paper collector currently uses Binance spot as a
supplemental proxy. The [PolyBolt integration](polybolt.md) requires
credentials to collect Chainlink TWAP.

```powershell
python -m polyreversal.reference_audit --db data/predictor-live.sqlite --output reports/reference-audit.json
```

The audit compares direction from spot and reconstructed trailing TWAP
against resolved outcomes at several horizons. It integrates a step-price
series using only observations up to the decision time, rejecting gaps over
five seconds. It reports paired accuracy and each method's coverage
separately. At zero seconds the result is a settlement proxy check.

Binance prices differ from Chainlink and exchange timestamps do not prove
local receipt time. Missing coverage can bias accuracy substantially. These
results do not validate trading profitability or establish that the proxy
matches the contract's settlement feed.

Run the source alignment check with

```powershell
python -m polyreversal.reference_alignment --output reports/reference-alignment.json
```

It compares stored contract descriptions with the latest snapshot source
labels. Unknown descriptions and missing or proxy sources are flagged.
A matching label does not verify the exact settlement observation.

Updated collectors record local ingestion time alongside each new reference
price. Inspect delay and missing legacy receipts with

```powershell
python -m polyreversal.reference_latency --hours 24
```

The running collector must use the updated source to record these fields.
Ingestion time includes local processing delay and depends on the machine clock.
