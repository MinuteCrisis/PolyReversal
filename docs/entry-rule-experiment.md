# Entry threshold experiment

Four fixed entry thresholds were replayed with the same $25 starting balance and risk limits. These archives were previously inspected, so the results are exploratory.

| Entry threshold | PolyOrderbooks base net | Conservative net | Combined base net |
| --- | ---: | ---: | ---: |
| 0.10 | -$1.00 | -$1.05 | -$0.26 |
| 0.15 | -$1.26 | -$1.57 | -$0.73 |
| 0.20 | +$4.90 | +$8.05 | -$0.84 |
| 0.25 | +$7.75 | +$0.34 | -$0.81 |

The 0.25 rule improved the short base replay and deteriorated sharply under conservative execution. No threshold was promoted. The combined replay is affected by the gross-exposure minimum-size constraint described in [targeted validation](targeted-validation.md). Its sparse trades cannot establish a general ranking.

Reproduce with `python -m scripts.evaluate_entry_rules` and optionally `--combined` or `--scenario conservative`. Results are saved under `reports/`. The [saved evidence](targeted-evidence) includes daily metrics and limitations. No real orders were submitted.
