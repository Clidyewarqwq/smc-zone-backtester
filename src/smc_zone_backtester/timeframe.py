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

# --- 0.3.0: explicit no-look-ahead guards (metamorphic, machine-checked) ---

def closed_htf_bars_available(base_index: int, factor: int) -> int:
    """How many HTF bars are fully closed before base bar ``base_index``."""
    if factor < 1: raise ValidationError("factor must be >= 1")
    if base_index < 0: raise ValidationError("base_index must be >= 0")
    return base_index // factor

def htf_available_at(base_index: int, factor: int) -> int:
    """First base index at which the HTF bar containing ``base_index`` is usable."""
    if factor < 1: raise ValidationError("factor must be >= 1")
    return (base_index // factor + 1) * factor

def audit_no_lookahead(candles: list[Candle], factors: list[int], *,
                       fast: int = 5, slow: int = 20,
                       cuts: list[int] | None = None) -> dict:
    """Metamorphic audit: truncating the future must not change the past.

    For each cut point, recompute MTF confluence on ``candles[:cut]`` and
    require it to equal the full-series prefix.  Any mismatch is proof of
    look-ahead leakage.  This is a test you run on *your* pipeline, not a
    claim you take on faith.
    """
    full = mtf_confluence(candles, factors, fast=fast, slow=slow)
    points = cuts or sorted({max(1, len(candles) // 4), max(1, len(candles) // 2),
                             max(1, 3 * len(candles) // 4), len(candles)})
    violations = []
    for cut in points:
        if not 1 <= cut <= len(candles):
            raise ValidationError(f"cut {cut} out of range")
        prefix = mtf_confluence(candles[:cut], factors, fast=fast, slow=slow)
        for i, (a, b) in enumerate(zip(prefix, full)):
            if a.score != b.score or a.votes != b.votes:
                violations.append({"cut": cut, "index": i,
                                   "prefix_score": a.score, "full_score": b.score})
                break
    return {"factors": list(factors), "cuts": points,
            "violations": violations, "ok": not violations}
