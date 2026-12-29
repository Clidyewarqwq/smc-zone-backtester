"""Multi-timeframe resampling and higher-timeframe bias (no look-ahead).

A higher-timeframe (HTF) bar is only usable once it has *closed*, so the
bias attached to base bars inside HTF block ``k`` is computed from HTF
bars ``0..k-1`` only.  This is the classic trap in naive MTF backtests:
using the still-forming HTF candle leaks future information.
"""
from __future__ import annotations
from dataclasses import dataclass
from .exceptions import ValidationError
from .models import Candle, Zone

def resample(candles: list[Candle], factor: int, *, drop_partial: bool = True) -> list[Candle]:
    """Aggregate every ``factor`` consecutive bars into one HTF bar."""
    if not isinstance(factor, int) or isinstance(factor, bool) or factor < 1:
        raise ValidationError("factor must be an integer >= 1")
    if factor == 1:
        return list(candles)
    out: list[Candle] = []
    for i in range(0, len(candles), factor):
        chunk = candles[i:i + factor]
        if len(chunk) < factor and drop_partial:
            break
        out.append(Candle(timestamp=chunk[0].timestamp, open=chunk[0].open,
                          high=max(c.high for c in chunk), low=min(c.low for c in chunk),
                          close=chunk[-1].close, volume=sum(c.volume for c in chunk)))
    return out

def ema(values: list[float], period: int) -> list[float]:
    if period < 1: raise ValidationError("period must be >= 1")
    if not values: return []
    k = 2.0 / (period + 1); out = [float(values[0])]
    for v in values[1:]: out.append(out[-1] + k * (v - out[-1]))
    return out

def _bias_series(htf: list[Candle], fast: int, slow: int) -> list[int]:
    if fast >= slow: raise ValidationError("fast period must be < slow period")
    closes = [c.close for c in htf]; f, s = ema(closes, fast), ema(closes, slow)
    return [1 if a > b else -1 if a < b else 0 for a, b in zip(f, s)]

def htf_bias(candles: list[Candle], factor: int, *, fast: int = 5, slow: int = 20) -> list[int]:
    """Per-base-bar HTF trend bias in {-1, 0, +1}, closed bars only."""
    htf = resample(candles, factor, drop_partial=False)
    bias = _bias_series(htf, fast, slow)
    # block k sees bias[k-1]; first block has no closed HTF bar -> 0
    return [bias[i // factor - 1] if i // factor >= 1 else 0 for i in range(len(candles))]

@dataclass(frozen=True)
class Confluence:
    index: int; score: float; votes: dict[int, int]
    @property
    def direction(self) -> str: return "long" if self.score > 0 else "short" if self.score < 0 else "neutral"
    def to_dict(self) -> dict: return {"index": self.index, "score": round(self.score, 6),
                                       "votes": {str(k): v for k, v in self.votes.items()}, "direction": self.direction}

def mtf_confluence(candles: list[Candle], factors: list[int], *, fast: int = 5, slow: int = 20,
                   weights: list[float] | None = None) -> list[Confluence]:
    """Weighted vote of HTF biases; score normalised to [-1, 1]."""
    if not factors: raise ValidationError("factors must not be empty")
    w = weights or [1.0] * len(factors)
    if len(w) != len(factors) or any(x <= 0 for x in w):
        raise ValidationError("weights must match factors and be > 0")
    series = [htf_bias(candles, f, fast=fast, slow=slow) for f in factors]
    total = sum(w); out = []
    for i in range(len(candles)):
        votes = {f: s[i] for f, s in zip(factors, series)}
        out.append(Confluence(i, sum(wi * s[i] for wi, s in zip(w, series)) / total, votes))
    return out

def filter_zones_by_bias(zones: list[Zone], bias: list[int], *, allow_neutral: bool = True) -> list[Zone]:
    """Keep zones whose direction agrees with HTF bias at creation time."""
    kept = []
    for z in zones:
        b = bias[z.created_index] if 0 <= z.created_index < len(bias) else 0
        if b == 0 and allow_neutral: kept.append(z)
        elif (b > 0 and z.direction == "long") or (b < 0 and z.direction == "short"): kept.append(z)
    return kept
