# Direct net-return regression

Install research extras and run

```powershell
python -m pip install -e ".[research]"
python -m polyreversal.net_return_regression --cache data/sequential-gensx-gap60.jsonl --output reports/net-return-regression.json
```

The experiment keeps the first eligible signal per market, including
unfilled signals with zero P&L. It fits ridge regression to simulated
net dollars. The chronological 60/20/20 split purges labels unavailable
at the training and validation boundaries. Validation selects the
penalty and threshold with at least 50% coverage. The test compares the
selected policy with a constant predictor and taking all signals.

The initial archive test selected 96 of 218 signals, earning $6.83
versus $36.05 for taking all. Regression MSE was 1.795 versus 1.727
for the constant predictor. These isolated counterfactual returns omit
portfolio capital competition and use sparse books and assumed fees.
The reused archive is exploratory. No policy was promoted.
