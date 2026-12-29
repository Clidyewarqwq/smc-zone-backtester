"""Core domain models: candles, zones, and completed trades.

All models are plain dataclasses with explicit validation in
``__post_init__`` so invalid data fails loudly at construction time
instead of silently corrupting a backtest.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .exceptions import ValidationError

DIRECTIONS = ("long", "short")
ZONE_KINDS = ("fvg_bull", "fvg_bear", "ob_bull", "ob_bear")


def _check_price(name: str, value: float) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValidationError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(value) or value <= 0:
        raise ValidationError(f"{name} must be finite and > 0, got {value!r}")


@dataclass(frozen=True)
class Candle:
    """One OHLCV bar. ``timestamp`` is kept as supplied (ISO string or epoch)."""

    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def __post_init__(self) -> None:
        if not str(self.timestamp).strip():
            raise ValidationError("timestamp must not be empty")
        for name in ("open", "high", "low", "close"):
            _check_price(name, getattr(self, name))
        if not math.isfinite(self.volume) or self.volume < 0:
            raise ValidationError(f"volume must be finite and >= 0, got {self.volume!r}")
        if self.high < max(self.open, self.close):
            raise ValidationError(
                f"high ({self.high}) < max(open, close) at {self.timestamp}"
            )
        if self.low > min(self.open, self.close):
            raise ValidationError(
                f"low ({self.low}) > min(open, close) at {self.timestamp}"
            )
        if self.high < self.low:
            raise ValidationError(f"high < low at {self.timestamp}")

    @property
    def body(self) -> float:
        """Absolute size of the candle body."""
        return abs(self.close - self.open)

    @property
    def range(self) -> float:
        return self.high - self.low

    @property
    def body_ratio(self) -> float:
        """Body as a fraction of the full range (0 for a zero-range bar)."""
        return self.body / self.range if self.range > 0 else 0.0


@dataclass
class Zone:
    """A price zone (FVG or order block) that may host a probe order.

    ``created_index`` is the index of the candle at whose close the zone
    becomes known (no look-ahead). A zone is single-use: the first touch
    consumes it permanently (``invalidated``), whether or not a trade
    results from that touch.
    """

    id: str
    kind: str
    direction: str
    low: float
    high: float
    created_index: int
    source_index: int
    group: str = ""  # e.g. "ob_bull_int"; used for live-set retention caps
    touched: bool = False
    invalidated: bool = False

    def __post_init__(self) -> None:
        if self.kind not in ZONE_KINDS:
            raise ValidationError(f"unknown zone kind {self.kind!r}")
        if self.direction not in DIRECTIONS:
            raise ValidationError(f"unknown direction {self.direction!r}")
        _check_price("low", self.low)
        _check_price("high", self.high)
        if self.low >= self.high:
            raise ValidationError(f"zone low ({self.low}) must be < high ({self.high})")
        if self.created_index < 0 or self.source_index < 0:
            raise ValidationError("zone indices must be >= 0")

    @property
    def width(self) -> float:
        return self.high - self.low

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2.0

    def is_touched_by(self, candle: Candle) -> bool:
        """True when the candle's range intersects the zone."""
        return candle.low <= self.high and candle.high >= self.low

    def consume(self) -> None:
        """Mark the zone touched and permanently invalidated."""
        self.touched = True
        self.invalidated = True

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "direction": self.direction,
            "low": self.low,
            "high": self.high,
            "created_index": self.created_index,
            "source_index": self.source_index,
            "group": self.group,
            "touched": self.touched,
            "invalidated": self.invalidated,
        }


@dataclass
class Trade:
    """A completed (closed) layered position."""

    id: int
    zone_id: str
    zone_kind: str
    direction: str
    entry_index: int
    exit_index: int
    avg_entry_price: float
    exit_price: float
    lots: float
    filled_layers: int
    total_layers: int
    pnl: float
    fees: float = 0.0
    funding: float = 0.0
    exit_reason: str = "unknown"  # take_profit | liquidation | end_of_data
    trend_strength: float = 0.0
    layer_prices: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.direction not in DIRECTIONS:
            raise ValidationError(f"unknown direction {self.direction!r}")
        _check_price("avg_entry_price", self.avg_entry_price)
        if self.exit_price < 0 or not math.isfinite(self.exit_price):
            raise ValidationError(f"exit_price must be finite and >= 0, got {self.exit_price!r}")
        if self.lots <= 0:
            raise ValidationError("lots must be > 0")
        if not (1 <= self.filled_layers <= self.total_layers):
            raise ValidationError("filled_layers must be within [1, total_layers]")
        if self.exit_index < self.entry_index:
            raise ValidationError("exit_index must be >= entry_index")

    @property
    def is_win(self) -> bool:
        return self.pnl > 0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "zone_kind": self.zone_kind,
            "direction": self.direction,
            "entry_index": self.entry_index,
            "exit_index": self.exit_index,
            "avg_entry_price": round(self.avg_entry_price, 8),
            "exit_price": round(self.exit_price, 8),
            "lots": self.lots,
            "filled_layers": self.filled_layers,
            "total_layers": self.total_layers,
            "pnl": round(self.pnl, 8),
            "fees": round(self.fees, 8),
            "funding": round(self.funding, 8),
            "exit_reason": self.exit_reason,
            "trend_strength": round(self.trend_strength, 8),
            "layer_prices": [round(p, 8) for p in self.layer_prices],
        }
