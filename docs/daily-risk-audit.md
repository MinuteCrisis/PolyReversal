# Daily loss exposure audit

Run `python -m polyreversal.daily_risk_audit --model baseline` against the local paper database. The command opens the database read-only.

The audit estimates outstanding first-leg costs plus realized daily losses at each entry. Flagged entries exceed the remaining daily loss budget under the assumption that outstanding first legs lose their full cost. Partial exits, hedges, and pending orders are not reconstructed. Results are diagnostic estimates and do not establish the P&L of a stricter policy.

The frozen forward strategy remains unchanged.
