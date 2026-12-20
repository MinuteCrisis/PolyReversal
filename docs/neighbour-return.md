# Neighbour return experiment

Run `python -m polyreversal.neighbour_return --cache data/sequence-gensx-touch-v1.jsonl --output reports/neighbour-return-gensx.json`.

The experiment keeps the first signal per market, uses only labels available
at each chronological training cutoff, and compares a nearest-neighbour
net-return gate with taking all signals and abstaining. Parameters are
selected on validation data. Test results are held out from selection.

On the Gensx cache the selected neighbour rule earned $15.79 across 218
test signals, versus $36.05 for taking all. These are sums of isolated
simulated signals, with no shared $25 capital constraint. Validation
selected taking all. Neither result establishes live profitability.
Repeated use of the same history limits the holdout's evidential value.
