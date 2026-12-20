# DeepSeek source review

The signed-in DeepSeek DeepThink conversation reviewed four source bundles
covering the simulator, prearmed policy, core dependencies and execution
research. These bundles exclude private databases, credentials and runtime
files. They cover selected source files, not the entire repository.

## Local verification

- The sell path passes slippage as the minimum raw bid to
  `LiquidityLedger.quote`. The execution then subtracts slippage.
  This protects against a negative adjusted price. The intended minimum
  acceptable net sell price should be specified before changing behavior.
- `completed_pair` compares hedged shares with original shares. After a
  partial exit, remaining shares can be fully paired while the original
  quantity remains larger. Whether to classify this as a completed pair
  depends on the metric definition. Add a separate remaining-pair metric
  before changing the existing historical metric.
- The report receives cost-basis equity and then explicitly sets actual
  cash. Those fields have distinct meanings. No cash accounting error
  was established.
- The supplemental hash omits core files directly, but evaluation also
  calls the base gate, whose policy identity includes the core build
  fingerprint and candidate source. The claim of no invalidation was
  incomplete.
- Target selection deliberately requires full depth. Partial fills are
  omitted from this research approximation. Its impact needs sensitivity
  testing against the partial-fill simulator.

No frozen policy or validation manifest was changed based on the review.
