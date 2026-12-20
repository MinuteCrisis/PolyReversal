"""Register the sell-stop candidate for the existing forward evaluator."""
from .shadow_forward import CANDIDATES, main
from .prearmed_sell_stop import PrearmedSellStop

CANDIDATES["prearmed_sell_stop"] = (PrearmedSellStop, "prearmed_sell_stop.py")


if __name__ == "__main__":
    main()
