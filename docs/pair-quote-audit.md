# Complementary quote audit

Run `python -m polyreversal.pair_quote_audit --hours 3` to scan the
local order-book history for simultaneous complementary quotes. The
default quantity is five shares per side, with a $5 total budget.
The audit walks displayed asks, charges fees at each level, and checks
whether a profitable quote is still visible at least two seconds later.
It records the first qualifying signal per market.

The audit measures quote availability. It does not simulate atomic
execution, queue position, partial fills, or capital competition.
Two available books do not guarantee both orders can execute. This
diagnostic supplements the sequential reversal strategy and does not
change the paper bot.
