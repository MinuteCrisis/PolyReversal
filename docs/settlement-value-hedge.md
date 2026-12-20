# Settlement-value hedge experiment

This experiment compares a fixed pair-cost cap with a rule that also asks
whether buying the complement has positive estimated incremental value
relative to holding the first share. Both use the same isolated entry paths,
30-second decision nodes, next-observation execution and a 0.97 pair cap.
The estimator calibrates first-side book midpoints using settled training
paths. The chronological split excludes labels unavailable at the cutoff.

```powershell
.\.runtime\python.exe -m polyreversal.settlement_value_hedge --hours 24 --output reports/settlement-value-hedge-live.json
```

On the initial recorded sample, 68 paths trained the estimator and 29 were
held out. Fixed locking produced -2.06 summed dollars per share across paths,
versus -4.32 for the value rule and holding. The value rule vetoed all 12
first quoted opportunities. Eleven were executable at the next observation.
The result does not support promotion. The units are isolated per-share sums
and do not represent a $25 portfolio. Missing paths and unfilled entries are
excluded. Book midpoint calibration is a proxy.

## DeepThink review

The new review recommends queue-aware fills, joint hedge-failure accounting,
and settlement-reference checks. Its proposed formula is useful for a
single equal-size hedge with fixed costs. With first cost a, second cost b,
hedge success probability q and conditional first-side loss probability r
given hedge failure, expected profit per share is
q*(1-a-b) + (1-q)*(1-a-r). Variable fills and prices require a richer ledger.

Queue priority and latency assumptions need verification. Paper orders alone
cannot establish actual queue position or market impact. The suggested
250 ms data cadence exceeds the current snapshot resolution. Use recorded
resolution outcomes for settlement accounting and reference data to audit
the settlement proxy. No new policy was promoted from this review.
