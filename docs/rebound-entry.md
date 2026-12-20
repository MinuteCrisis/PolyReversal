# Rebound entry experiment

Run `python -m polyreversal.rebound_entry --hours 6` locally.
The experiment waits for a cheap outcome ask to rise by 1, 2 or 4 cents
from a low observed in the previous 60 seconds, while remaining within
the entry limit. Each market is simulated separately with fees, latency
and depth. Unconfirmed signals earn zero and remain in the denominator.
Incomplete paths are censored. The experiment does not change the running
bot. Its results exclude portfolio competition and do not prove live fills.

The initial six-hour evaluation found 98 eligible markets and 20 censored.
Baseline lost $20.13 across isolated simulations. The 1, 2 and 4 cent
confirmation rules lost $29.29, $42.65 and $35.17 respectively. These
exploratory results do not support promoting the rules.
