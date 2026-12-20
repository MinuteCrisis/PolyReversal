# Reversal prediction research

The experimental predictor estimates whether the first eligible entry can
complete a profitable opposite-side purchase before expiry. Labels use the
paper execution simulator, including fees, latency, depth and minimum sizes.
Markets with gaps exceeding 15 seconds after the signal are excluded.
The model is not enabled by default.

## Methods and references

- [mlfinpy labeling](https://github.com/baobach/mlfinpy/blob/main/mlfinpy/labeling/labeling.py)
  and its [labeling guide](https://mlfinpy.readthedocs.io/en/stable/Labelling.html)
  describe triple-barrier and meta-labeling. We use an independently implemented
  event label based on the executable hedge target and market expiry.
  mlfinpy is [MIT licensed](https://github.com/baobach/mlfinpy/blob/main/LICENSE).
- [Optimal Mean Reversion Trading with Transaction Costs and Stop-Loss Exit](https://arxiv.org/abs/1411.5062)
  discusses mean-reverting spreads and transaction costs. Our trailing local
  drift estimate supplies a half-life feature when enough observations exist.
  A short, bounded order-book series may violate the model assumptions.
- [Freqtrade strategies](https://github.com/freqtrade/freqtrade-strategies)
  provide examples of indicator-based trading rules. Existing RSI and band
  indicators remain research features. Their spot-market results do not establish
  a Polymarket reversal advantage.

## Local workflow

The public-data collector writes no orders and stops at its saved deadline.

```powershell
python -m polyreversal.predictor_data --status
python -m polyreversal.predictor --db data/predictor-live.sqlite --output reports/predictor.json --model-output reports/predictor-model.json
python -m polyreversal.predictor_replay --model reports/predictor-model.json
python -m polyreversal.predictor --audit-output reports/signals.jsonl --walk-forward --output reports/walk-forward.json
python -m polyreversal.predictor_replay --model reports/predictor-model.json --forward
python -m polyreversal.predictor_data --stop
```

The model export requires sufficient settled chronological folds and a
threshold selected on validation data. The test fold is reserved for evaluation.
Reports include precision, recall, sample counts and Brier scores against a
constant baseline. The replay compares paper portfolios on the held-out period.
Repeat on fresh periods before deciding whether to enable a model. Candidate
selection can sacrifice recall for precision, and simulated fills may differ
from actual execution.

## Failure analysis and repeated evaluation

The JSONL audit contains entry-time features, simulated execution events,
realized P&L, and outcome categories for each eligible first signal. Categories
include no executed trade, profitable pairs, unhedged losses and partial
hedges. Review the event trace to distinguish a blocked or unfilled entry from
a failed hedge. Markets with incomplete post-signal books are excluded.

The model learns a second estimate for the probability of a net loss. Validation
can select a loss-probability cap and success threshold. Both precision and
net P&L per eligible signal must improve on the validation baseline before a
policy is exported. The exported model is frozen. The forward replay uses
intervals after its freeze time.

Walk-forward evaluation refits on settled historical labels and evaluates
disjoint later blocks. It reports each block separately. Small samples may
produce no selected policy. Repeated feature changes against the same test
blocks can overfit them. Fresh forward data remains necessary.

Validation thresholds must improve both precision and net P&L per eligible
signal over taking every signal. The denominator includes skipped signals and
unfilled entries. The isolated signal calculation assumes each signal has
capital available. The portfolio replay separately accounts for competing
positions and reserve limits. An unhedged position can make or lose money at
settlement and contributes its actual simulated P&L.

## Execution audit

The simulator consumes displayed asks for buys and bids for sells after the
configured delay. It tracks consumed depth, applies the recorded fee rate at
each simulated match price, and settles unhedged shares using the resolved
outcome. A sold position does not count as a completed pair.

The model still assumes available displayed liquidity at the next sampled
observation, immediate collateral recovery after a complete pair, and no
additional merge costs. It cannot establish queue position or real fills.
The [Polymarket fee documentation](https://docs.polymarket.com/trading/fees)
describes the taker formula. The [position documentation](https://docs.polymarket.com/concepts/positions-tokens)
describes merging complete sets. Test delayed merges and adverse execution
before using paper results as evidence of executable profit.
