"""Zone detection: fair value gaps (FVG), swing pivots, order blocks (OB).

Definitions (three consecutive candles A, B, C):

* Bullish FVG: ``C.low > A.high`` -> zone ``[A.high, C.low]``, direction long.
* Bearish FVG: ``C.high < A.low`` -> zone ``[C.high, A.low]``, direction short.
* The middle candle B must pass a body filter:
  ``|B.close - B.open| / (B.high - B.low) >= fvg_min_body_ratio``.

Order blocks are swing-pivot candles: a swing-low pivot candle's
``[low, high]`` range is a bullish OB (long), a swing-high pivot's range
is a bearish OB (short). Two pivot scales are tracked -- internal
(``±internal_window``) and swing (``±swing_window``). Detection returns
every candidate tagged with its group; the engine keeps only the most
recent ``ob_keep`` live zones per group (older untouched ones expire),
which is the live-trading semantics and avoids discarding early zones
with hindsight.

Zones become known only at the close of their confirmation candle
(FVG: candle C; OB: pivot + window), so the engine never looks ahead.
"""

from __future__ import annotations

import logging

from .models import Candle, Zone

logger = logging.getLogger(__name__)


def detect_fvg(candles: list[Candle], min_body_ratio: float = 0.3) -> list[Zone]:
    """Detect all FVG zones in chronological order."""
    zones: list[Zone] = []
    for i in range(2, len(candles)):
        a, b, c = candles[i - 2], candles[i - 1], candles[i]
        if b.body_ratio < min_body_ratio:
            continue
        if c.low > a.high:
            zones.append(
                Zone(
                    id=f"fvg_bull-{i}",
                    kind="fvg_bull",
                    direction="long",
                    low=a.high,
                    high=c.low,
                    created_index=i,
                    source_index=i - 1,
                )
            )
        elif c.high < a.low:
            zones.append(
                Zone(
                    id=f"fvg_bear-{i}",
                    kind="fvg_bear",
                    direction="short",
                    low=c.high,
                    high=a.low,
                    created_index=i,
                    source_index=i - 1,
                )
            )
    logger.debug("detected %d FVG zones", len(zones))
    return zones


def find_swing_highs(candles: list[Candle], left: int, right: int) -> list[int]:
    """Indices whose high strictly exceeds ``left`` bars before and ``right`` after."""
    out: list[int] = []
    for i in range(left, len(candles) - right):
        h = candles[i].high
        if all(h > candles[j].high for j in range(i - left, i)) and all(
            h > candles[j].high for j in range(i + 1, i + right + 1)
        ):
            out.append(i)
    return out


def find_swing_lows(candles: list[Candle], left: int, right: int) -> list[int]:
    """Indices whose low is strictly below ``left`` bars before and ``right`` after."""
    out: list[int] = []
    for i in range(left, len(candles) - right):
        low = candles[i].low
        if all(low < candles[j].low for j in range(i - left, i)) and all(
            low < candles[j].low for j in range(i + 1, i + right + 1)
        ):
            out.append(i)
    return out


def detect_order_blocks(
    candles: list[Candle],
    internal_window: int = 5,
    swing_window: int = 50,
) -> list[Zone]:
    """Detect all OB zone candidates, tagged by group.

    Groups: ``ob_bear_int``, ``ob_bull_int``, ``ob_bear_swing``,
    ``ob_bull_swing``. Retention (most recent ``ob_keep`` live per
    group) is enforced by the engine as zones go live, not here, so
    early zones are not discarded with hindsight. A pivot found at both
    scales is de-duplicated (the earlier confirmation -- internal --
    wins).
    """
    groups: list[list[Zone]] = []
    for window, tag in ((internal_window, "int"), (swing_window, "swing")):
        bearish = [
            Zone(
                id=f"ob_bear-{tag}-{i}",
                kind="ob_bear",
                direction="short",
                low=candles[i].low,
                high=candles[i].high,
                created_index=i + window,
                source_index=i,
                group=f"ob_bear_{tag}",
            )
            for i in find_swing_highs(candles, window, window)
            if candles[i].high > candles[i].low
        ]
        bullish = [
            Zone(
                id=f"ob_bull-{tag}-{i}",
                kind="ob_bull",
                direction="long",
                low=candles[i].low,
                high=candles[i].high,
                created_index=i + window,
                source_index=i,
                group=f"ob_bull_{tag}",
            )
            for i in find_swing_lows(candles, window, window)
            if candles[i].high > candles[i].low
        ]
        groups.append(bearish)
        groups.append(bullish)

    seen: set[tuple[int, str]] = set()
    zones: list[Zone] = []
    for group in groups:  # internal groups first: earlier confirmation wins
        for zone in group:
            key = (zone.source_index, zone.direction)
            if key in seen:
                continue
            seen.add(key)
            zones.append(zone)
    zones.sort(key=lambda z: (z.created_index, z.id))
    logger.debug("detected %d OB zones", len(zones))
    return zones


def detect_zones(
    candles: list[Candle],
    *,
    enable_fvg: bool = True,
    enable_ob: bool = True,
    fvg_min_body_ratio: float = 0.3,
    ob_internal_window: int = 5,
    ob_swing_window: int = 50,
) -> list[Zone]:
    """Detect FVG and/or OB zones, sorted by confirmation index."""
    zones: list[Zone] = []
    if enable_fvg:
        zones.extend(detect_fvg(candles, fvg_min_body_ratio))
    if enable_ob:
        zones.extend(
            detect_order_blocks(candles, ob_internal_window, ob_swing_window)
        )
    zones.sort(key=lambda z: (z.created_index, z.id))
    return zones


def trend_strength(candles: list[Candle], index: int, lookback: int = 20) -> float:
    """Absolute fractional move over ``lookback`` bars ending at ``index``."""
    start = max(0, index - lookback)
    base = candles[start].close
    if base <= 0 or start == index:
        return 0.0
    return abs(candles[index].close - base) / base
