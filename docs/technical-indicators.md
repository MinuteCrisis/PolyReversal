# Reference indicators and trend study

Run `./scripts/research-tools.ps1 -Action Indicators` for current
per-asset indicators. The report aggregates observed reference prices
into ten-second bars and includes the current partial bar. It identifies
the source and age. Missing inputs produce null indicators. VWAP
requires actual traded reference volume, which the snapshot adapter
does not supply. With OHLC and volume, the calculation uses a
volume-weighted typical-price approximation.

Run `./scripts/research-tools.ps1 -Action Trend` for the fixed ADX
entry-gate experiment. It uses only observations through the first
eligible signal, abstains without sufficiently continuous reference
data, and evaluates the final 30% of intervals. Incomplete paths are
censored. The reference may be a settlement proxy.

The initial six-hour study did not establish positive returns.
The gate remains research-only. Isolated market simulations omit shared
capital competition and cannot establish real fills.
