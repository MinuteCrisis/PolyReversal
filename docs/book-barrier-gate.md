# Order-book barrier experiment

The experiment estimates a lower hedge-price barrier hit using the previous
60 seconds of opposite asks. Drift is shrunk toward zero and volatility is
floored. Estimates use only observations through the entry timestamp. A
Brownian approximation may poorly describe bounded, discrete quotes.

Run `python -m polyreversal.book_barrier_gate --db data/historical-polyorderbooks-15m.sqlite --output reports/book-barrier-polyorderbooks.json`.

The threshold is selected on earlier signals whose outcomes were available
before the test boundary. On the archive the validation selected only one
signal and the test selected none. The zero test P&L represents abstention.
The baseline lost $6.91 on the 26 isolated test signals. The experiment
excludes incomplete paths and portfolio competition. The gate is unvalidated
and remains disabled.
