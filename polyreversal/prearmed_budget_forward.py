"""Register the combined paper candidate with the frozen forward gate."""
from .shadow_forward import CANDIDATES, main
from .prearmed_budget_simulator import PrearmedBudgetSimulator

CANDIDATES["prearmed_budget"] = (PrearmedBudgetSimulator, "prearmed_budget_simulator.py")


if __name__ == "__main__":
    main()
