# Prospective prearmed execution validation

The original prearmed policy and supplemental execution checks were frozen
before the start of the 30-day UTC window. The manifests are in
`docs/validation`. The original policy gate remains unchanged.

```powershell
.\.runtime\python.exe -m polyreversal.forward_stress_gate evaluate --manifest docs/validation/prearmed-hedge-v1.json --supplement docs/validation/prearmed-stress-v1.json
```

Until the window ends the command reports collecting. After the window it
requires the original statistical gate, strict two-sided book coverage, and
positive lower bootstrap bounds for both daily P&L and improvement over control
under each of the conservative and fee/queue proxy scenarios. Each replay
starts with $25. The proxy reduces displayed depth and applies adverse price
movement and fee rounding. It does not establish actual queue position,
maker fills or exchange fee rounding. The evaluation can take considerable
time on a month of snapshots.

Changes to the frozen policy or validation code invalidate the evidence.
Do not tune the policy against this window and then reuse it as a holdout.
A passing paper gate still requires separate execution and eligibility review.
