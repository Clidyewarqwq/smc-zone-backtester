"""Order-flow proxies and liquidity-sweep detection from OHLCV only.

True order flow needs tick / footprint data.  What OHLCV *can* support is
a signed-volume proxy: where the close sits inside the bar range weights
volume toward buyers or sellers.  Treat every output here as a proxy,
never as measured aggressor flow.
"""
from __future__ import annotations
from dataclasses import dataclass
from .exceptions import ValidationError
from .models import Candle

def candle_delta(c: Candle) -> float:
    """Signed-volume proxy in [-volume, +volume]; 0 for a zero-range bar."""
    if c.range <= 0: return 0.0
    pos = (c.close - c.low) / c.range          # 0 = closed on low, 1 = on high
    return (2.0 * pos - 1.0) * c.volume

def cumulative_delta(candles: list[Candle], *, reset_every: int | None = None) -> list[float]:
    out, acc = [], 0.0
    for i, c in enumerate(candles):
        if reset_every and i and i % reset_every == 0: acc = 0.0
        acc += candle_delta(c); out.append(acc)
    return out

def delta_divergence(candles: list[Candle], lookback: int = 20) -> list[int]:
    """+1 bullish divergence (price LL, CVD HL), -1 bearish, else 0."""
    if lookback < 2: raise ValidationError("lookback must be >= 2")
    cvd = cumulative_delta(candles); out = [0] * len(candles)
    for i in range(lookback, len(candles)):
        win = range(i - lookback, i)
        if candles[i].low < min(candles[j].low for j in win) and cvd[i] > min(cvd[j] for j in win): out[i] = 1
        elif candles[i].high > max(candles[j].high for j in win) and cvd[i] < max(cvd[j] for j in win): out[i] = -1
    return out

def swing_points(candles: list[Candle], window: int = 5) -> tuple[list[int], list[int]]:
    """Indices of swing highs / lows confirmed ``window`` bars later."""
    if window < 1: raise ValidationError("window must be >= 1")
    highs, lows = [], []
    for i in range(window, len(candles) - window):
        seg = candles[i - window:i + window + 1]
        if candles[i].high == max(c.high for c in seg): highs.append(i)
        if candles[i].low == min(c.low for c in seg): lows.append(i)
    return highs, lows

@dataclass(frozen=True)
class LiquidityPool:
    side: str; price: float; touches: int; indices: tuple[int, ...]
    def to_dict(self) -> dict: return {"side": self.side, "price": self.price, "touches": self.touches, "indices": list(self.indices)}

def liquidity_pools(candles: list[Candle], *, window: int = 5, tolerance_pct: float = 0.001) -> list[LiquidityPool]:
    """Equal-high / equal-low clusters where resting stops plausibly sit."""
    if tolerance_pct < 0: raise ValidationError("tolerance_pct must be >= 0")
    highs, lows = swing_points(candles, window); pools = []
    for side, idxs, attr in (("high", highs, "high"), ("low", lows, "low")):
        used: set[int] = set()
        for i in idxs:
            if i in used: continue
            p = getattr(candles[i], attr)
            group = [j for j in idxs if abs(getattr(candles[j], attr) - p) <= p * tolerance_pct]
            if len(group) >= 2:
                used.update(group)
                pools.append(LiquidityPool(side, sum(getattr(candles[j], attr) for j in group) / len(group),
                                           len(group), tuple(group)))
    return sorted(pools, key=lambda x: x.price)

@dataclass(frozen=True)
class Sweep:
    index: int; side: str; level: float; extreme: float; close: float
    wick_ratio: float; volume_ratio: float; delta: float
    @property
    def direction(self) -> str: return "long" if self.side == "low" else "short"
    def to_dict(self) -> dict: return {**self.__dict__, "direction": self.direction}

def detect_sweeps(candles: list[Candle], *, lookback: int = 20, min_wick_ratio: float = 0.5) -> list[Sweep]:
    """Liquidity sweep: wick beyond the prior range, close back inside.

    A sweep of lows (stops below, close reclaimed) is a long candidate;
    a sweep of highs is a short candidate.  Confirmation is the close of
    the sweep bar itself -- no future bars are consulted.
    """
    if lookback < 2: raise ValidationError("lookback must be >= 2")
    if not 0 <= min_wick_ratio <= 1: raise ValidationError("min_wick_ratio must be in [0, 1]")
    out = []
    for i in range(lookback, len(candles)):
        c, prior = candles[i], candles[i - lookback:i]
        avg_vol = sum(x.volume for x in prior) / lookback or 1.0
        vr = c.volume / avg_vol
        lo = min(x.low for x in prior); hi = max(x.high for x in prior)
        if c.range > 0 and c.low < lo and c.close > lo:
            wick = (min(c.open, c.close) - c.low) / c.range
            if wick >= min_wick_ratio: out.append(Sweep(i, "low", lo, c.low, c.close, wick, vr, candle_delta(c)))
        if c.range > 0 and c.high > hi and c.close < hi:
            wick = (c.high - max(c.open, c.close)) / c.range
            if wick >= min_wick_ratio: out.append(Sweep(i, "high", hi, c.high, c.close, wick, vr, candle_delta(c)))
    return out

def absorption_score(candles: list[Candle], lookback: int = 20) -> list[float]:
    """High volume + small body/range = absorption proxy, in [0, ~inf)."""
    out = []
    for i, c in enumerate(candles):
        prior = candles[max(0, i - lookback):i]
        avg = (sum(x.volume for x in prior) / len(prior)) if prior else c.volume or 1.0
        out.append((c.volume / avg if avg else 0.0) * (1.0 - c.body_ratio))
    return out

def displacement(candles: list[Candle], lookback: int = 20) -> list[float]:
    """Body size relative to the trailing average range (impulse gauge)."""
    out = []
    for i, c in enumerate(candles):
        prior = candles[max(0, i - lookback):i]
        avg = (sum(x.range for x in prior) / len(prior)) if prior else c.range or 1.0
        out.append(c.body / avg if avg else 0.0)
    return out

# --- 0.3.0: footprint proxy, volume profile, enriched sweep confluence ---
from dataclasses import dataclass as _dc

@_dc(frozen=True)
class FootprintBar:
    index: int; buy_volume: float; sell_volume: float; delta: float; imbalance: float
    def to_dict(self) -> dict: return dict(self.__dict__)

def footprint_proxy(candles: list[Candle]) -> list[FootprintBar]:
    """Split each bar's volume into buy/sell by close location (proxy)."""
    out = []
    for i, c in enumerate(candles):
        d = candle_delta(c); buy = (c.volume + d) / 2.0; sell = c.volume - buy
        imb = (buy - sell) / c.volume if c.volume else 0.0
        out.append(FootprintBar(i, buy, sell, d, imb))
    return out

@_dc(frozen=True)
class ProfileBin:
    low: float; high: float; buy_volume: float; sell_volume: float
    @property
    def total(self) -> float: return self.buy_volume + self.sell_volume
    @property
    def delta(self) -> float: return self.buy_volume - self.sell_volume
    def to_dict(self) -> dict:
        return {"low": self.low, "high": self.high, "buy_volume": self.buy_volume,
                "sell_volume": self.sell_volume, "total": self.total, "delta": self.delta}

def orderflow_profile(candles: list[Candle], *, bins: int = 24,
                      value_area_pct: float = 0.70) -> dict:
    """Volume-by-price profile with POC and value area (OHLCV proxy).

    Each bar's buy/sell split is spread uniformly over its range.
    """
    if bins < 2: raise ValidationError("bins must be >= 2")
    if not 0 < value_area_pct <= 1: raise ValidationError("value_area_pct in (0,1]")
    if not candles: raise ValidationError("candles must not be empty")
    lo = min(c.low for c in candles); hi = max(c.high for c in candles)
    if hi <= lo: raise ValidationError("price range is degenerate")
    width = (hi - lo) / bins
    buy = [0.0] * bins; sell = [0.0] * bins
    for c, fp in zip(candles, footprint_proxy(candles)):
        a = max(0, min(bins - 1, int((c.low - lo) / width)))
        b = max(0, min(bins - 1, int((min(c.high, hi - 1e-12) - lo) / width)))
        span = b - a + 1
        for j in range(a, b + 1):
            buy[j] += fp.buy_volume / span; sell[j] += fp.sell_volume / span
    profile = [ProfileBin(lo + j * width, lo + (j + 1) * width, buy[j], sell[j])
               for j in range(bins)]
    poc = max(range(bins), key=lambda j: profile[j].total)
    total = sum(p.total for p in profile) or 1.0
    chosen, acc, l, r = {poc}, profile[poc].total, poc, poc
    while acc < value_area_pct * total and (l > 0 or r < bins - 1):
        nxt_l = profile[l - 1].total if l > 0 else -1.0
        nxt_r = profile[r + 1].total if r < bins - 1 else -1.0
        if nxt_r >= nxt_l: r += 1; chosen.add(r); acc += profile[r].total
        else: l -= 1; chosen.add(l); acc += profile[l].total
    return {"bins": [p.to_dict() for p in profile],
            "poc_price": (profile[poc].low + profile[poc].high) / 2.0,
            "poc_index": poc,
            "value_area_low": profile[min(chosen)].low,
            "value_area_high": profile[max(chosen)].high,
            "total_volume": total,
            "net_delta": sum(p.delta for p in profile)}

def cvd_slope(candles: list[Candle], lookback: int = 20) -> list[float]:
    """Per-bar CVD change over trailing window, normalised by volume."""
    if lookback < 1: raise ValidationError("lookback must be >= 1")
    cvd = cumulative_delta(candles); out = []
    for i in range(len(candles)):
        j = max(0, i - lookback)
        vol = sum(c.volume for c in candles[j:i + 1]) or 1.0
        out.append((cvd[i] - (cvd[j - 1] if j else 0.0)) / vol)
    return out

def sweep_quality(sweep: Sweep, *, pool_distance_pct: float | None = None,
                  mtf_bias: int = 0) -> float:
    """0..~3 confluence score: wick + volume + pool proximity + MTF agree."""
    score = sweep.wick_ratio + min(1.0, sweep.volume_ratio / 2.0)
    if pool_distance_pct is not None:
        score += max(0.0, 0.5 - pool_distance_pct * 100.0)
    want = 1 if sweep.direction == "long" else -1
    if mtf_bias == want: score += 0.5
    elif mtf_bias == -want: score -= 0.5
    return round(score, 6)

def enriched_sweeps(candles: list[Candle], *, lookback: int = 20,
                    min_wick_ratio: float = 0.5,
                    mtf_factors: list[int] | None = None) -> list[dict]:
    """Sweeps annotated with liquidity-pool proximity and closed-bar MTF bias.

    MTF bias at the sweep bar uses only HTF bars closed before it
    (``timeframe.htf_bias``), so annotation cannot leak the future.
    """
    from .timeframe import mtf_confluence
    pools = liquidity_pools(candles)
    conf = mtf_confluence(candles, mtf_factors) if mtf_factors else None
    out = []
    for s in detect_sweeps(candles, lookback=lookback, min_wick_ratio=min_wick_ratio):
        same = [p for p in pools if p.side == s.side]
        dist = min((abs(p.price - s.level) / s.level for p in same), default=None)
        bias = 0
        if conf is not None:
            sc = conf[s.index].score; bias = 1 if sc > 0 else -1 if sc < 0 else 0
        d = s.to_dict()
        d.update({"pool_distance_pct": dist, "mtf_bias": bias,
                  "quality": sweep_quality(s, pool_distance_pct=dist, mtf_bias=bias),
                  "delta_confirms": (s.delta > 0) == (s.direction == "long")})
        out.append(d)
    return out
