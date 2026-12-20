from math import sqrt


def clamp(x):
    return max(0.0, min(1.0, x))


def indicators(prices, volumes=None, period=14):
    """Trailing indicators using only observations already available."""
    if len(prices) < 2:
        return {"rsi": 50.0, "z": 0.0, "atr_proxy": 0.0, "trend": 0.0, "vwap_deviation": 0.0}
    p = prices[-period-1:]
    changes = [b-a for a, b in zip(p, p[1:])]
    gain = sum(max(x, 0) for x in changes)
    loss = sum(max(-x, 0) for x in changes)
    rsi = 50 if gain == loss == 0 else (100 if loss == 0 else 100 - 100 / (1 + gain / loss))
    mean = sum(p) / len(p)
    sd = sqrt(sum((x-mean)**2 for x in p) / len(p))
    movement = sum(abs(x) for x in changes)
    weights = volumes[-len(p):] if volumes and len(volumes) >= len(p) else [1] * len(p)
    total = sum(weights)
    vwap = sum(x*w for x, w in zip(p, weights)) / total if total else mean
    return {"rsi": rsi, "z": (p[-1]-mean)/sd if sd else 0,
            "band_lower": mean-2*sd, "band_upper": mean+2*sd,
            "atr_proxy": movement/len(changes), "trend": abs(p[-1]-p[0])/movement if movement else 0,
            "vwap_deviation": p[-1]-vwap}


def ohlc_indicators(bars, period=14):
    """Wilder-style trailing true range and directional strength (simple ADX approximation)."""
    if len(bars) < 2:
        return {"atr": 0.0, "adx": 0.0}
    tr, plus, minus = [], [], []
    dx = []
    for prev, cur in zip(bars, bars[1:]):
        tr.append(max(cur["high"]-cur["low"], abs(cur["high"]-prev["close"]), abs(cur["low"]-prev["close"])))
        up, down = cur["high"]-prev["high"], prev["low"]-cur["low"]
        plus.append(up if up > down and up > 0 else 0)
        minus.append(down if down > up and down > 0 else 0)
        a, b = sum(plus[-period:]), sum(minus[-period:])
        dx.append(100 * abs(a-b)/(a+b) if a+b else 0)
    return {"atr": sum(tr[-period:])/len(tr[-period:]), "adx": sum(dx[-period:])/len(dx[-period:])}


WEIGHTS = {"historical": .25, "mean_reversion": .20, "trend_weakness": .15,
           "crossings": .15, "imbalance": .10, "time": .10, "liquidity": .05}


def score(history, side, historical_rate=0.5):
    """Heuristic score, not a calibrated probability. Missing inputs remain neutral."""
    s = history[-1]
    history = [x for x in history if x.reference_source == s.reference_source]
    prices = [x.underlying for x in history if x.underlying is not None]
    ind = indicators(prices)
    crossings = 0
    refs = [x.underlying-x.opening for x in history if x.underlying is not None and x.opening is not None]
    crossings = sum(a*b < 0 for a, b in zip(refs, refs[1:]))
    book = s.book(side)
    bid = sum(x.size for x in book.bids[:3])
    ask = sum(x.size for x in book.asks[:3])
    parts = {"historical": historical_rate,
             "mean_reversion": clamp(abs(ind["z"])/2) if len(prices) >= 3 else .5,
             "trend_weakness": 1-ind["trend"] if len(prices) >= 3 else .5,
             "crossings": clamp(crossings/3) if refs else .5,
             "imbalance": bid/(bid+ask) if bid+ask else .5,
             "time": clamp((s.end-s.ts)/600),
             "liquidity": clamp(ask/20)}
    return sum(WEIGHTS[k]*v for k, v in parts.items()), parts
