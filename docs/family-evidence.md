# Comparing frozen candidates

`family_evidence` provides a supplemental Bonferroni-adjusted moving-block
bootstrap for daily P&L and improvement over control. Supply each compared
frozen manifest and the total number of candidates in the comparison family.
The family size must include any additional candidates inspected when making
the selection. The tool cannot infer unrecorded experiments.

```powershell
python -m polyreversal.family_evidence --family-size 4 --manifest data/forward-adaptive-hedge-v2.json --manifest data/forward-daily-budget-v2.json --manifest data/forward-prearmed-hedge-v1.json --manifest data/forward-prearmed-budget-v1.json
```

The example covers four named candidates only. The audit waits for each
window to end before replaying it. It is approximate and does not establish
book coverage, actual execution, account eligibility or promotion readiness.
Repeated inspection can invalidate the inference. Existing frozen gates
remain unchanged.
