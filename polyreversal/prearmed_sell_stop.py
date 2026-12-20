"""Paper candidate with a fixed ten-cent bid stop and a 180-second wait."""
import hashlib
from dataclasses import replace
from pathlib import Path

from .prearmed_budget_simulator import PrearmedBudgetSimulator

BASE_HASH = "144ad629020e585e49c5bd0124a5821f4faf6fac3cdc4b542093d27bfb883410"


class PrearmedSellStop(PrearmedBudgetSimulator):
    def __init__(self, config, **kwargs):
        source = Path(__file__).with_name("prearmed_budget_simulator.py").read_bytes()
        if hashlib.sha256(source).hexdigest() != BASE_HASH:
            raise ValueError("Prearmed budget implementation changed")
        super().__init__(replace(config, exit_policy="sell", stop_bid=.10, max_wait=180), **kwargs)

