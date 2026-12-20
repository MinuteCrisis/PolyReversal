"""Shared capital allocation policy for research and paper execution."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Limits:
    initial: float
    exposure: float
    reserve: float
    daily_loss: float


def limits(config, equity, day_open_equity):
    """Size against cost-basis equity; keep a cash floor and a daily loss anchor."""
    if not all(isfinite(x) and x >= 0 for x in (equity, day_open_equity)):
        raise ValueError("Equity must be finite and nonnegative")
    if config.sizing_mode == "fixed":
        return Limits(config.initial_budget, config.max_exposure, config.reserve, config.daily_loss)
    return Limits(equity * config.initial_fraction, equity * config.exposure_fraction,
                  max(config.reserve, equity * config.reserve_fraction),
                  day_open_equity * config.daily_loss_fraction)
