"""Register the prearmed hedge candidate with the frozen forward gate."""
from .shadow_forward import CANDIDATES, main
from .prearmed_hedge_simulator import PrearmedHedgeSimulator

CANDIDATES["prearmed"] = (PrearmedHedgeSimulator, "prearmed_hedge_simulator.py")

if __name__ == "__main__":
    main()
