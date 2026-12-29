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
