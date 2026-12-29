"""Data-quality validation: catch gaps, duplicates and outliers early.

``load_csv`` already rejects structurally invalid rows.  This module
audits a *loaded* series for the subtler problems that silently bias a
backtest: missing bars, stale repeated prices, zero-volume stretches and
return outliers (bad ticks) that manufacture fake FVGs / sweeps.
"""
from __future__ import annotations
import math, statistics
from dataclasses import dataclass, field
from datetime import datetime
from .exceptions import DataError
from .models import Candle

@dataclass
class DataQualityReport:
    n_candles: int; score: float; issues: list[str] = field(default_factory=list)
    gaps: list[int] = field(default_factory=list); duplicate_timestamps: int = 0
    out_of_order: int = 0; zero_volume: int = 0; flat_bars: int = 0
    outlier_indices: list[int] = field(default_factory=list); stale_runs: int = 0
    median_interval_seconds: float | None = None
    @property
    def ok(self) -> bool: return self.score >= 80.0
    def to_dict(self) -> dict:
        return {"n_candles": self.n_candles, "score": round(self.score, 2), "ok": self.ok,
                "issues": self.issues, "gaps": self.gaps,
                "duplicate_timestamps": self.duplicate_timestamps, "out_of_order": self.out_of_order,
                "zero_volume": self.zero_volume, "flat_bars": self.flat_bars,
                "outlier_indices": self.outlier_indices, "stale_runs": self.stale_runs,
                "median_interval_seconds": self.median_interval_seconds}

def _parse_ts(ts: str) -> float | None:
    try: return float(ts)
    except (TypeError, ValueError): pass
    try: return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError: return None

def validate_candles(candles: list[Candle], *, outlier_z: float = 8.0,
                     gap_factor: float = 1.5, strict: bool = False) -> DataQualityReport:
    if not candles: raise DataError("no candles to validate")
    n = len(candles); issues: list[str] = []
    seen: set[str] = set(); dup = 0
    for c in candles:
        if c.timestamp in seen: dup += 1
        seen.add(c.timestamp)
    times = [_parse_ts(c.timestamp) for c in candles]
    gaps: list[int] = []; out_of_order = 0; median_interval = None
    if all(t is not None for t in times) and n > 2:
        diffs = [b - a for a, b in zip(times, times[1:])]  # type: ignore[operator]
        out_of_order = sum(1 for d in diffs if d <= 0)
        positive = [d for d in diffs if d > 0]
        if positive:
            median_interval = statistics.median(positive)
            gaps = [i + 1 for i, d in enumerate(diffs) if d > median_interval * gap_factor]
    zero_volume = sum(1 for c in candles if c.volume == 0)
    flat = sum(1 for c in candles if c.range == 0)
    stale = 0; run = 1
    for a, b in zip(candles, candles[1:]):
        run = run + 1 if b.close == a.close and b.volume == 0 else 1
        if run == 5: stale += 1
    returns = [math.log(b.close / a.close) for a, b in zip(candles, candles[1:])]
    outliers: list[int] = []
    if len(returns) >= 10:
        med = statistics.median(returns)
        mad = statistics.median([abs(r - med) for r in returns]) or 1e-12
        outliers = [i + 1 for i, r in enumerate(returns) if abs(r - med) / (1.4826 * mad) > outlier_z]
    penalty = (min(dup, 10) * 5 + min(out_of_order, 10) * 5 + min(len(gaps), 20) * 1.5
               + min(len(outliers), 10) * 2 + (zero_volume / n) * 20 + (flat / n) * 20 + min(stale, 5) * 2)
    if dup: issues.append(f"{dup} duplicate timestamp(s)")
    if out_of_order: issues.append(f"{out_of_order} non-increasing timestamp step(s)")
    if gaps: issues.append(f"{len(gaps)} time gap(s) > {gap_factor}x median interval at indices {gaps[:10]}")
    if outliers: issues.append(f"{len(outliers)} return outlier(s) (robust z > {outlier_z}) at {outliers[:10]}")
    if zero_volume == n: issues.append("all bars have zero volume: order-flow proxies are meaningless")
    elif zero_volume / n > 0.2: issues.append(f"{zero_volume}/{n} bars have zero volume")
    if flat / n > 0.05: issues.append(f"{flat}/{n} flat (zero-range) bars")
    if stale: issues.append(f"{stale} stale run(s) of >=5 identical zero-volume closes")
    report = DataQualityReport(n, max(0.0, 100.0 - penalty), issues, gaps, dup, out_of_order,
                               zero_volume, flat, outliers, stale, median_interval)
    if strict and not report.ok:
        raise DataError(f"data quality score {report.score:.1f} < 80: {'; '.join(issues)}")
    return report
