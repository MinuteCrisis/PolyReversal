"""Causal technical indicators on explicitly supplied OHLC bars."""
from math import isfinite, sqrt


def _smooth(values, period):
    if len(values) < period:
        return []
    current = sum(values[:period])/period
    result = [current]
    for value in values[period:]:
        current += (value-current)/period
        result.append(current)
    return result


def calculate(bars, opening=None, period=14):
    """Return Wilder RSI, ATR and ADX plus trailing bands and VWAP.

    Bars contain high, low, close and optional traded volume. Missing
    indicators remain None until enough observations are available.
    """
    if period < 2:
        raise ValueError("Period must be at least two")
    if opening is not None and (not isfinite(opening) or opening <= 0):
        raise ValueError("Invalid opening price")
    for b in bars:
        h, l, c = b["high"], b["low"], b["close"]
        if not all(isfinite(v) and v > 0 for v in (h, l, c)) or not l <= c <= h:
            raise ValueError("Invalid OHLC bar")
        if b.get("volume") is not None and (not isfinite(b["volume"]) or b["volume"] < 0):
            raise ValueError("Invalid volume")
    result = dict(rsi=None, atr=None, adx=None, z=None, band_lower=None,
                  band_upper=None, vwap=None, vwap_deviation=None, opening_crossings=None)
    if not bars:
        return result
    closes = [b["close"] for b in bars]
    tail = closes[-period:]
    if len(tail) == period:
        mean = sum(tail)/period
        sd = sqrt(sum((v-mean)**2 for v in tail)/period)
        result.update(z=(tail[-1]-mean)/sd if sd else 0.0,
                      band_lower=mean-2*sd, band_upper=mean+2*sd)
        window = bars[-period:]
        if all(b.get("volume") is not None for b in window):
            volume = sum(b["volume"] for b in window)
            if volume:
                vwap = sum((b["high"]+b["low"]+b["close"])/3*b["volume"]
                           for b in window)/volume
                result.update(vwap=vwap, vwap_deviation=closes[-1]-vwap)
    if opening is not None:
        # Ignore exact touches when counting crossings.
        signs = [1 if c > opening else -1 for c in closes if c != opening]
        result["opening_crossings"] = sum(a != b for a,b in zip(signs, signs[1:]))
    changes, ranges, plus, minus = [], [], [], []
    for prev, cur in zip(bars, bars[1:]):
        changes.append(cur["close"]-prev["close"])
        ranges.append(max(cur["high"]-cur["low"], abs(cur["high"]-prev["close"]),
                          abs(cur["low"]-prev["close"])))
        up, down = cur["high"]-prev["high"], prev["low"]-cur["low"]
        plus.append(up if up > down and up > 0 else 0)
        minus.append(down if down > up and down > 0 else 0)
    gains = _smooth([max(0, x) for x in changes], period)
    losses = _smooth([max(0, -x) for x in changes], period)
    if gains:
        gain, loss = gains[-1], losses[-1]
        result["rsi"] = (50.0 if gain == loss == 0 else 100.0 if loss == 0
                         else 100-100/(1+gain/loss))
    atr = _smooth(ranges, period)
    if atr:
        result["atr"] = atr[-1]
        p, m = _smooth(plus, period), _smooth(minus, period)
        dx = []
        for tr, up, down in zip(atr, p, m):
            di_up, di_down = (100*up/tr, 100*down/tr) if tr else (0, 0)
            dx.append(100*abs(di_up-di_down)/(di_up+di_down) if di_up+di_down else 0)
        adx = _smooth(dx, period)
        if adx:
            result["adx"] = adx[-1]
    return result


def observed_bars(samples, seconds=10):
    """Aggregate ordered (timestamp, price) reference samples into observed bars."""
    if seconds <= 0:
        raise ValueError("Bar duration must be positive")
    bars, previous = [], float("-inf")
    for ts, price in samples:
        if not isfinite(ts) or not isfinite(price) or price <= 0 or ts < previous:
            raise ValueError("Invalid or unordered reference samples")
        bucket = int(ts//seconds)
        if not bars or bars[-1]["bucket"] != bucket:
            bars.append({"bucket": bucket, "high": price, "low": price, "close": price})
        else:
            bar = bars[-1]
            bar.update(high=max(bar["high"], price), low=min(bar["low"], price), close=price)
        previous = ts
    return bars
