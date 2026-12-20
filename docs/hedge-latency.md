# Hedge latency comparison

Run

```powershell
python -m polyreversal.hedge_latency_study --db data/predictor-live.sqlite --output reports/hedge-latency-live.json
```

The study compares standing hedge assumptions with reactive submissions
that incur execution latency after the quote is observed. It uses the
same chronological blocks, fees and execution stresses for each policy.
Standing fills assume available displayed depth and do not establish
queue priority. The reactive variant also uses the target at submission
time, so this is a comparison of execution policies.

On the captured live history both variants lost in every block under
all three stresses. These blocks are exploratory and each starts at $25.
