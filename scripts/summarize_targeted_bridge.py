"""Summarize signed P&L and quantity/unit-economics effects from the trade diff."""
import json
from collections import Counter
from pathlib import Path


def summarize(diff):
    rows, counts = [], Counter()
    quantity_effect = unit_effect = 0.
    for row in diff["rows"]:
        a, b = row["base"]["trade"], row["conservative"]["trade"]
        category = row["category"]
        counts[category] += 1
        item = {"market":row["market"], "category":category, "delta":row["delta"]}
        if a and b:
            qa, qb = a["first_leg_shares"], b["first_leg_shares"]
            quantity = (qb-qa)*a["pnl"]/qa
            unit = qb*(b["pnl"]/qb-a["pnl"]/qa)
            if abs(quantity+unit-row["delta"]) > 1e-8:
                raise ValueError("Shared trade bridge failed")
            quantity_effect += quantity
            unit_effect += unit
            item.update(quantity_effect=quantity, unit_economics_effect=unit)
        else:
            missing = row["conservative" if a else "base"]["events"]
            gate = missing.get("diagnostic_gate", {})
            observation = ("entry_unfilled" if "entry_unfilled" in missing else
                           "position_slots_full" if gate.get("positions") == 2 and not gate.get("seen")
                           else "other_or_unresolved")
            counts[category+":"+observation] += 1
            item.update(missing_side_observation=observation, gate=gate)
        rows.append(item)
    return {"counts":dict(counts), "shared_quantity_effect":quantity_effect,
            "shared_unit_economics_effect":unit_effect, "rows":rows,
            "note":"Quantity effect uses baseline P&L per entry share. Residual includes execution, "
                   "settlement and hedge changes. Gate observations are not proof of a counterfactual fill."}


if __name__ == "__main__":
    data = json.loads(Path("reports/conservative-trade-diff.json").read_text(encoding="utf-8"))
    result = summarize(data)
    Path("reports/targeted-bridge-summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print({k:v for k,v in result.items() if k != "rows"})
