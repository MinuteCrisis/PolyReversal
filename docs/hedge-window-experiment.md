# Hedge window experiment

The fixed hedge waiting windows below were replayed on the same PolyOrderbooks archive with unchanged risk limits and $25 starting capital. Results are exploratory because the archive was previously inspected.

| Window (seconds) | Base net | Conservative net |
| --- | ---: | ---: |
| 60 | $3.02 | $2.78 |
| 120 | $6.36 | $3.75 |
| 180 | $1.78 | $3.33 |
| 300 | $4.90 | $8.05 |
| 450 | $0.98 | -$0.30 |

No window was promoted. The strongest base and conservative results differ, and neither establishes repeatable $2/day earnings. [Base evidence](targeted-evidence/hedge-windows-base.json) and [conservative evidence](targeted-evidence/hedge-windows-conservative.json) include daily metrics.

Run `python -m scripts.evaluate_hedge_windows` with optional `--scenario conservative`. Inspect the running paper portfolio with `python -m scripts.forward_target_status`. This opens the database read-only and reports heartbeat ages and realized P&L. Daily values may be partial.
