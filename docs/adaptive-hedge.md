# Adaptive hedge target

The experimental target starts at the configured pair cost, then increases to
at least 0.90 after 60 seconds, 0.95 after 120 seconds and 0.97 after 180
seconds. Targets include acquisition fees. Entry sizing accounts for the
largest scheduled target and existing exposure checks still apply.

Run `python -m polyreversal.adaptive_hedge_replay --db data/historical-gensx.sqlite --output reports/adaptive-hedge-gensx.json` for the historical comparison.

Results were mixed across blocks and execution assumptions. The adaptive
policy remains a paper shadow. Run
`python -m polyreversal.adaptive_hedge_shadow --interval 60` to compare
independent $25 control and adaptive portfolios using incoming books.
The report is `reports/adaptive-hedge-shadow.json`. Checkpoints are stored
separately. P&L refreshes include shadow results and loss investigations.
The replay loop mirrors the frozen simulator and requires parity tests when
the original changes.

## Forward validation

Version 2 manifests freeze the candidate implementation and validation code
before the next full UTC day. Both candidates require 30 complete days.
The version 1 manifests lack the validation-code fingerprint and are invalid.

Run `python -m polyreversal.shadow_forward evaluate --manifest data/forward-adaptive-hedge-v2.json`
or use `data/forward-daily-budget-v2.json` for the budget candidate.
The gate replays independent $25 portfolios, checks daily book coverage and
pending positions, and compares daily P&L with the matched control using a
block bootstrap. The $2 daily target is reported separately. Passing this
research gate does not authorize live orders.
