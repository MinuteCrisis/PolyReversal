# Paper execution stress

Replay each candidate over its own persisted window with

```powershell
.\.runtime\python.exe -m polyreversal.shadow_stress --candidate prearmed
.\.runtime\python.exe -m polyreversal.shadow_stress --candidate prearmed_budget
.\.runtime\python.exe -m polyreversal.shadow_stress --candidate prearmed_sell_stop
```

Each report checks base replay against the saved result. The conservative
scenario uses three seconds of latency, half displayed depth and one cent of
adverse price movement. The severe scenario uses five seconds, quarter depth
and two cents of adverse movement. Different assumptions can change which
trades fill, so P&L need not decrease monotonically. Candidate windows can
differ. These simulations cannot establish actual fills or queue priority.
