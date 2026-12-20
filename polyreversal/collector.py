import json
import logging
import math
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from .models import Snapshot

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
COINS = ("BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "BNB")
log = logging.getLogger(__name__)


def request(url, body=None, attempts=4, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    for n in range(attempts):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "PolyReversal/0.1",
                                        "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or n == attempts-1:
                raise
            delay = e.headers.get("Retry-After", "")
            time.sleep(min(30, float(delay)) if delay.replace(".", "", 1).isdigit() else min(15, 2**n+random.random()))
        except (OSError, TimeoutError):
            if n == attempts-1:
                raise
            time.sleep(min(15, 2**n+random.random()))


def array(value):
    return json.loads(value) if isinstance(value, str) else value


def opening_metadata(event, market, start, observed):
    """Read the event's published opening only for an explicit 60s TWAP market."""
    raw = market.get("raw") or {}
    config = market.get("cryptoMarketConfig") or (raw.get("cryptoMarketConfig") if isinstance(raw, dict) else {}) or {}
    metadata = event.get("eventMetadata") or {}
    if (not isinstance(config, dict) or not isinstance(metadata, dict)
            or config.get("twapEnabled") is not True or config.get("twapLookbackSeconds") != 60
            or observed < start):
        return None
    value = metadata.get("priceToBeat")
    if isinstance(value, bool):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    return {"source": "chainlink_twap", "observed": observed, "price": price}


def refresh_openings(markets):
    """Fetch missing published openings without changing the market universe."""
    def one(m):
        try:
            events = request(GAMMA+"/events?"+urllib.parse.urlencode({"slug": m["slug"]}),
                             attempts=1, timeout=6)
            for event in events:
                if event.get("slug") != m["slug"]:
                    continue
                for market in event.get("markets", []):
                    if market.get("conditionId") != m["market"] or market.get("slug") != m["slug"]:
                        continue
                    opening = opening_metadata(event, market, m["start"], time.time())
                    if opening:
                        return m["market"], opening
        except (OSError, ValueError, TypeError, KeyError):
            log.debug("Opening metadata unavailable for %s", m.get("slug"))
        return None
    if not markets:
        return {}
    with ThreadPoolExecutor(max_workers=len(markets)) as pool:
        return dict(result for result in pool.map(one, markets) if result)


def attach_minimums(markets):
    ids = [m[k] for m in markets for k in ("up_id", "down_id")]
    books = request(CLOB+"/books", [{"token_id": x} for x in ids], attempts=1)
    minimums = {str(b["asset_id"]): float(b["min_order_size"]) for b in books}
    ticks = {str(b["asset_id"]): b.get("tick_size") for b in books}
    for m in markets:
        m["min_up"], m["min_down"] = minimums[m["up_id"]], minimums[m["down_id"]]
        m.pop("tick_up", None)
        m.pop("tick_down", None)
        m.update(tick_metadata(ticks[m["up_id"]], ticks[m["down_id"]]))
        if min(m["min_up"], m["min_down"]) <= 0:
            raise ValueError("Invalid minimum order size")
    return markets


def tick_metadata(up, down):
    """Preserve verified book tick sizes when the feed supplies them."""
    from decimal import Decimal, InvalidOperation
    result = {}
    for side, value in (("up", up), ("down", down)):
        if value is None:
            continue
        try:
            tick = Decimal(str(value))
            if tick.is_finite() and 0 < tick < 1:
                result["tick_"+side] = str(tick)
        except (InvalidOperation, ValueError):
            continue
    return result


def discover(coins=COINS, now=None):
    """Resolve current interval slugs through Gamma and validate outcome identities."""
    now = time.time() if now is None else now
    start = int(now)//900*900
    def one(coin):
        slug = f"{coin.lower()}-updown-15m-{start}"
        # Discovery runs again on reconnect. Bound each request so one
        # unavailable asset cannot delay all other assets for minutes.
        events = request(GAMMA+"/events?"+urllib.parse.urlencode({"slug": slug}),
                         attempts=1, timeout=6)
        result = []
        for event in events:
            for m in event.get("markets", []):
                if m.get("slug") != slug or not m.get("active") or m.get("closed") or not m.get("acceptingOrders") or not m.get("enableOrderBook"):
                    continue
                labels = [str(x).upper() for x in array(m.get("outcomes", []))]
                tokens = array(m.get("clobTokenIds", []))
                if len(labels) != 2 or set(labels) != {"UP", "DOWN"} or len(tokens) != 2:
                    continue
                ids = dict(zip(labels, tokens))
                schedule = m.get("feeSchedule") or {}
                if m.get("feesEnabled") is False:
                    rate = 0.0
                elif m.get("feesEnabled") is True and schedule.get("exponent") == 1 and schedule.get("takerOnly") is True and "rate" in schedule:
                    rate = float(schedule["rate"])
                else:
                    raise ValueError(f"No fee rate for {slug}")
                item = {"market": m["conditionId"], "slug": slug, "coin": coin,
                               "start": start, "end": start+900, "up_id": ids["UP"],
                               "down_id": ids["DOWN"], "fee_rate": rate,
                               "rules": m.get("description", "")}
                if event.get("slug") == slug:
                    opening = opening_metadata(event, m, start, time.time())
                    if opening:
                        item["reference_opening"] = opening
                result.append(item)
        return result
    with ThreadPoolExecutor(max_workers=max(1, len(coins))) as pool:
        futures = [pool.submit(one, coin) for coin in coins]
        result = []
        for f in futures:
            try:
                result.extend(f.result())
            except Exception as e:
                log.warning("Discovery failed: %s", e)
    if result:
        try:
            attach_minimums(result)
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("Cannot verify order minimums; skipping discovered markets")
            return []
    return result


def collect_once(markets, store, max_skew=5):
    ids = [m[k] for m in markets for k in ("up_id", "down_id")]
    if not ids:
        return 0
    books = request(CLOB+"/books", [{"token_id": x} for x in ids])
    return record_books(markets, books, store, max_skew)


def record_books(markets, books, store, max_skew=5):
    """Validate and persist fetched books on the SQLite connection's owning thread."""
    by_id = {str(b["asset_id"]): b for b in books}
    count = 0
    now = time.time()
    for m in markets:
        if not m["start"] <= now < m["end"]:
            continue
        if m["up_id"] not in by_id or m["down_id"] not in by_id:
            continue
        up, down = by_id[m["up_id"]], by_id[m["down_id"]]
        try:
            stamps = [float(b["timestamp"])/1000 for b in (up, down)]
            if abs(stamps[0]-stamps[1]) > max_skew or max(now-t for t in stamps) > max_skew:
                continue
            row = {k: m[k] for k in ("market", "coin", "start", "end", "fee_rate")}
            row.update(min_up=m["min_up"], min_down=m["min_down"])
            row.update(tick_metadata(up.get("tick_size"), down.get("tick_size")))
            row.update(ts=now, up={k: up[k] for k in ("asks", "bids")},
                       down={k: down[k] for k in ("asks", "bids")})
            Snapshot.parse(row)
            store.snapshot(row)
            count += 1
        except (KeyError, ValueError, TypeError):
            log.warning("Invalid book for %s", m["slug"])
    return count


def resolve(slug, attempts=4):
    events = request(GAMMA+"/events?"+urllib.parse.urlencode({"slug": slug}), attempts=attempts)
    for event in events:
        for m in event.get("markets", []):
            if m.get("slug") != slug or not m.get("closed"):
                continue
            labels, prices = array(m.get("outcomes", [])), array(m.get("outcomePrices", []))
            if len(labels) == len(prices) == 2 and sorted(float(p) for p in prices) == [0, 1]:
                return m["conditionId"], str(labels[[float(p) for p in prices].index(1)]).upper()
    return None


def resolve_market(m, attempts=1):
    """Read final payouts by labeled token identity, then fall back to Gamma."""
    try:
        url = "https://data-api.polymarket.com/v2/tokens?" + urllib.parse.urlencode({"condition": m["market"]})
        tokens = request(url, attempts=attempts)["data"]
        tokens = [t for t in tokens if t.get("condition_id") == m["market"]]
        expected = {m["up_id"]: "UP", m["down_id"]: "DOWN"}
        identities_match = (len(tokens) == 2 and {t["token_id"] for t in tokens} == set(expected)
                            and all(str(t.get("outcome", "")).upper() == expected[t["token_id"]]
                                    for t in tokens))
        if identities_match and {t.get("outcome_index") for t in tokens} == {0, 1}:
            resolution = request("https://data-api.polymarket.com/v2/resolutions?" +
                                 urllib.parse.urlencode({"condition": m["market"]}), attempts=attempts)
            for row in resolution.get("data", []):
                payouts = row.get("payouts") or []
                if (row.get("condition_id") == m["market"] and row.get("status") == "resolved"
                        and row.get("market_type") == "BINARY" and sorted(payouts) == [0, 1000000]):
                    winner = next(t for t in tokens if t["outcome_index"] == payouts.index(1000000))
                    return m["market"], expected[winner["token_id"]]
        if (len(tokens) == 2 and {t["token_id"] for t in tokens} == set(expected)
                and all(t.get("resolved") is True and t.get("closed") is True
                        and str(t.get("outcome", "")).upper() == expected[t["token_id"]]
                        and t.get("final_price") in (0, 1) for t in tokens)
                and sorted(t["final_price"] for t in tokens) == [0, 1]):
            winner = next(t for t in tokens if t["final_price"] == 1)
            return m["market"], expected[winner["token_id"]]
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Data API resolution unavailable for %s", m["slug"])
    return resolve(m["slug"], attempts)


def collect(store, interval=2, coins=COINS):
    markets, current = [], None
    next_resolution = 0
    while True:
        now = int(time.time())//900
        if now != current or not markets:
            markets = discover(coins)
            current = now if markets else None
            for m in markets:
                store.market(m)
        try:
            collect_once(markets, store)
            pending = store.unresolved()[:10] if time.time() >= next_resolution else []
            if pending:
                next_resolution = time.time()+30
            for m in pending:
                try:
                    result = resolve_market(m)
                    if result and result[1] in ("UP", "DOWN"):
                        store.outcome(*result)
                except (OSError, ValueError):
                    log.exception("Resolution lookup failed")
        except (OSError, ValueError):
            log.exception("Collection failed")
        time.sleep(interval)
