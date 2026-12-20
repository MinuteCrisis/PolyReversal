# Experimental daily exposure budget

The separate BudgetSimulator reserves daily loss headroom for pending entries
and the worst-case loss of open positions. It checks again at first-leg fill.
Guaranteed redemption of matching complementary shares reduces exposure.
The frozen simulator remains unchanged.

Run `python -m polyreversal.risk_budget_replay --db data/historical-gensx.sqlite --output reports/daily-budget-gensx.json`.

On Gensx, late-block base P&L moved from -$4.318 to -$3.785.
On PolyOrderbooks it moved from -$1.760 to -$1.941.
Earlier blocks and conservative execution were mixed. Promotion is unsupported.

The guard uses simulated costs and payouts. It cannot guarantee a daily loss
cap through price gaps, settlement timing, changing equity limits or real
execution. The simulator mirrors the frozen replay loop and requires parity
tests when that loop changes. Guard-disabled parity was also checked on 3,675
archived snapshots.

## Persistent paper shadow

Run `python -m polyreversal.daily_budget_shadow --interval 60` to update a
separate $25 guarded and control paper comparison every minute. It reads the
collector database and persists checkpoints in `data/daily-budget-shadow.sqlite`.
The output is `reports/daily-budget-shadow.json`. The P&L report includes
this file when present. The shadow starts at its first invocation and does
not place orders. A changed implementation requires a new state database.
