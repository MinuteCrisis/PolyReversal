"""Shared capital allocation policy for research and paper execution."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Limits:
    initial: float
    exposure: float
    reserve: float
    daily_loss: float


def limits(config, equity, day_open_equity, scale=1.0):
    """Size against cost-basis equity; keep a cash floor and a daily loss anchor."""
    if not all(isfinite(x) and x >= 0 for x in (equity, day_open_equity)):
        raise ValueError("Equity must be finite and nonnegative")
    if not isfinite(scale) or not 0 <= scale <= 1:
        raise ValueError("Invalid risk scale")
    if config.sizing_mode == "fixed":
        return Limits(config.initial_budget*scale, config.max_exposure*scale, config.reserve, config.daily_loss)
    return Limits(equity * config.initial_fraction*scale, equity * config.exposure_fraction*scale,
                  max(config.reserve, equity * config.reserve_fraction),
                  day_open_equity * config.daily_loss_fraction)
