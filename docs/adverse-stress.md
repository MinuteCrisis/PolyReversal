# Adverse execution sensitivity

Run a read-only paper replay:

    python -m polyreversal.adverse_stress --db data/predictor-live.sqlite --hours 2 --output reports/adverse-stress.json

The base uses the configured latency. Delay uses three seconds. Adverse uses
three seconds, half displayed depth and a one-cent execution penalty.
Severe uses five seconds, quarter depth and two cents worse prices.
These are synthetic sensitivity assumptions. Results depend on the recorded
books and do not estimate actual queue position, market impact or slippage.
Signal detection uses the original books. The penalty is applied only
when an order executes, and fills must still respect its submitted limit.
An order can therefore remain unfilled under a penalty.
Open positions are carried at cost.
