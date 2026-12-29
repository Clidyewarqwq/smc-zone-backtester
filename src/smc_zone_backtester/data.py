"""Market data: validated CSV loading and seeded synthetic generation."""

from __future__ import annotations

import csv
import logging
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .exceptions import DataError, ValidationError
from .models import Candle

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close")


def load_csv(path: str | Path) -> list[Candle]:
    """Load OHLCV candles from CSV with strict validation.

    Expected header: ``timestamp,open,high,low,close[,volume]``.
    Raises :class:`DataError` (with the offending line number) on a
    missing column, a non-numeric value, an invalid OHLC relationship,
    a duplicate timestamp, or an empty file.
    """
    p = Path(path)
    try:
        handle = p.open(newline="", encoding="utf-8")
    except OSError as exc:
        raise DataError(f"cannot open CSV file {p}: {exc}") from exc

    candles: list[Candle] = []
    seen_timestamps: set[str] = set()
    with handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise DataError(f"{p}: empty file, expected header {','.join(REQUIRED_COLUMNS)}")
        header = [h.strip().lower() for h in reader.fieldnames]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise DataError(f"{p}: missing column(s): {', '.join(missing)}")
        for line_no, raw in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
            if not any(row.values()):
                continue  # tolerate blank lines
            timestamp = row.get("timestamp", "")
            if not timestamp:
                raise DataError(f"{p} line {line_no}: empty timestamp")
            if timestamp in seen_timestamps:
                raise DataError(f"{p} line {line_no}: duplicate timestamp {timestamp!r}")
            seen_timestamps.add(timestamp)
            try:
                values = {c: float(row[c]) for c in ("open", "high", "low", "close")}
                volume = float(row["volume"]) if row.get("volume") else 0.0
            except (KeyError, ValueError) as exc:
                raise DataError(f"{p} line {line_no}: non-numeric OHLCV value ({exc})") from exc
            try:
                candles.append(Candle(timestamp=timestamp, volume=volume, **values))
            except ValidationError as exc:
                raise DataError(f"{p} line {line_no}: {exc}") from exc

    if not candles:
        raise DataError(f"{p}: no data rows")
    logger.info("loaded %d candles from %s", len(candles), p)
    return candles


def generate_synthetic(
    n: int = 500,
    seed: int = 42,
    start_price: float = 100.0,
    volatility: float = 0.01,
    drift: float = 0.0,
) -> list[Candle]:
    """Generate a deterministic random-walk candle series.

    The same ``seed`` always produces the same series, which makes it
    suitable for smoke tests and examples -- not for strategy validation.
    """
    if n < 1:
        raise DataError("n must be >= 1")
    if start_price <= 0:
        raise DataError("start_price must be > 0")
    if volatility < 0:
        raise DataError("volatility must be >= 0")

    rng = random.Random(seed)
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    candles: list[Candle] = []
    price = start_price
    for i in range(n):
        open_ = price
        change = rng.gauss(drift, volatility)
        close = max(open_ * (1 + change), 0.01)
        high = max(open_, close) * (1 + abs(rng.gauss(0, volatility / 2)))
        low = min(open_, close) * (1 - abs(rng.gauss(0, volatility / 2)))
        low = max(low, 0.01)
        volume = round(rng.uniform(100, 1000), 2)
        candles.append(
            Candle(
                timestamp=(start + timedelta(hours=i)).isoformat(),
                open=round(open_, 6),
                high=round(high, 6),
                low=round(low, 6),
                close=round(close, 6),
                volume=volume,
            )
        )
        price = close
    logger.info("generated %d synthetic candles (seed=%d)", n, seed)
    return candles
