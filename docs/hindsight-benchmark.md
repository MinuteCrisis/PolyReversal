# Hindsight benchmark

The command `python -m polyreversal.hindsight_benchmark --cache data/sequential-gensx-gap60.jsonl --output reports/hindsight-gensx.json` measures the maximum sum of positive net labels from selecting first signals with perfect foresight.

The benchmark assumes fixed isolated trade sizes. It ignores capital competition and missing markets. Observed UTC days can be partial. The target calculation assumes every winner is retained and measures the fraction of loss dollars that would need to be avoided. It cannot establish a viable strategy or a daily portfolio return.
