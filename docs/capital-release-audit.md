# Capital release audit

The paper simulator credits complete pairs immediately. Polymarket supports merging equal quantities of complementary positions into collateral. Actual release requires a successful transaction and confirmation. See [Polymarket Positions & Tokens](https://docs.polymarket.com/concepts/positions-tokens).

Run `python -m polyreversal.capital_release_audit reports/prearmed-ledger.csv` to calculate how much collateral would be unavailable under hypothetical confirmation delays. The audit excludes unbalanced or unverifiable pairs. It holds recorded fills fixed and does not estimate additional trades or net profit under delayed execution. The frozen forward policy remains unchanged.

## Portfolio replay

`python -m polyreversal.merge_delay_study --hours 2 --output reports/merge-delay-study.json` runs a separate research fork on resolved recorded markets. Complete pairs remain locked until the assumed delay elapses or settlement releases them first. Pending merges persist across checkpoints. The zero-delay scenario is compared with the frozen simulator. The fork does not model transaction costs, failed merges, or actual confirmation times.

The recorded two-hour study produced the same $24.5644 ending balance for 0, 30, 120 and 900 seconds, from $25 across two trades. This small sample cannot establish that release timing is immaterial or that the strategy is profitable.
