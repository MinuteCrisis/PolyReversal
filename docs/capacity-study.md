# Portfolio capacity study

Run `python -m polyreversal.capacity_study --hours 6 --as-of 1797771640.413632 --output reports/capacity-study.json` to reproduce the recorded comparison. The research replay matches the frozen baseline on trade details and ending equity.

The six-hour sample contained 119 complete markets. The baseline made three trades and ended at $23.8385 from $25. In 93 markets the exposure budget fell below the minimum share quantity. Two markets encountered the position limit. Counts are unique per reason and can overlap.

Increasing the exposure fraction from 20% to 22% or 24% still produced three trades and ended at $23.7188 or $23.5943 respectively. The drawdown controller can reduce effective exposure further. Increasing the position limit alone also encountered cash reservations. The smaller allocation produced zero trades because it could not meet minimum sizes.

These outcomes support keeping the existing limits while investigating minimum-size feasibility and entry quality. Raising exposure increases risk. No tested variant improved P&L in this sample, and none has been promoted. Complete-path selection and assumed fills limit the inference.

The research-only `size_to_initial_target` variant sizes against the initial pair target and clips subsequent hedge prices to the original exposure budget. It can make minimum-sized entries that the scheduled-target sizing rejects. In the same sample it made two trades, completed no hedges and ended at $22.6211. The daily loss limit then blocked further entries in 93 markets. The variant remains disabled. Tests cover minimum-size feasibility and the hedge exposure cap.
