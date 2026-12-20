"""A time-decayed, conservative gate based on settled per-asset returns."""
import math


def decayed(stats, coin, ts, half_life):
    count, total, squares, last = stats.get(coin, (0, 0, 0, ts))
    weight = math.exp(-math.log(2)*max(0, ts-last)/half_life)
    return count*weight, total*weight, squares*weight


def observe(stats, coin, ts, pnl, invested, half_life):
    if invested <= 0:
        return
    n, total, squares = decayed(stats, coin, ts, half_life)
    value = max(-1, min(2, pnl/invested))
    stats[coin] = [n+1, total+value, squares+value*value, ts]


def allows(stats, coin, ts, half_life, minimum, prior, z):
    n, total, squares = decayed(stats, coin, ts, half_life)
    if n < minimum:
        return True
    # Zero-centered prior with unit variance. This is a sizing heuristic.
    mean = total/(n+prior)
    uncertainty = math.sqrt((squares+prior)/(n+prior)**2)
    return mean+z*uncertainty >= 0
