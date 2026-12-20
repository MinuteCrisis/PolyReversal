# DeepSeek review follow-up

The review highlighted execution assumptions, censored paths and chronological
validation. The uploaded file was truncated by DeepSeek, so its conclusions
require verification against the local code.

The current simulator already charges fees per displayed level. Since
`p(1-p)` is concave, applying the fee to VWAP would overestimate the sum of
level fees at a fixed rate, before rounding. The review reversed that direction.
The fee precision audit separately compares assumed rounding groupings.

Run the joint execution sensitivity scenario with

```powershell
.\.runtime\python.exe -m polyreversal.shadow_stress --candidate prearmed --fee-queue-proxy --output reports/prearmed-fee-queue-proxy.json
```

This scenario uses five-second placement latency, 40% displayed depth on both
legs, one-cent adverse price movement and five-decimal half-up fees per level.
It is a sensitivity proxy. Actual queue position, maker fills and rebates remain
unverified. The original base and forward policies are unchanged.

The first prearmed replay returned +0.96 in base and -0.34 in this scenario.
These are simulated results over the same short window. Continue collecting
fresh data and verify execution assumptions before promotion.
