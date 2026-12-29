import unittest

from smc_zone_backtester.indicators import (
    detect_fvg,
    detect_order_blocks,
    find_swing_highs,
    find_swing_lows,
)
from smc_zone_backtester.models import Candle


def candle(i, open_, high, low, close):
    return Candle(timestamp=f"t{i}", open=open_, high=high, low=low, close=close)


class TestFVG(unittest.TestCase):
    def test_bullish_fvg_zone_bounds(self):
        candles = [
            candle(0, 9, 10, 8, 9.5),      # A: high = 10
            candle(1, 10, 12, 9.8, 11.8),  # B: strong body
            candle(2, 11.5, 13, 11, 12.5), # C: low = 11 > A.high
        ]
        zones = detect_fvg(candles, min_body_ratio=0.3)
        self.assertEqual(len(zones), 1)
        self.assertEqual(zones[0].kind, "fvg_bull")
        self.assertEqual(zones[0].direction, "long")
        self.assertEqual((zones[0].low, zones[0].high), (10, 11))
        self.assertEqual(zones[0].created_index, 2)

    def test_bearish_fvg_zone_bounds(self):
        candles = [
            candle(0, 21, 22, 20, 20.5),   # A: low = 20
            candle(1, 20, 20.2, 18, 18.2), # B: strong body
            candle(2, 18.5, 19, 17, 17.5), # C: high = 19 < A.low
        ]
        zones = detect_fvg(candles, min_body_ratio=0.3)
        self.assertEqual(len(zones), 1)
        self.assertEqual(zones[0].kind, "fvg_bear")
        self.assertEqual(zones[0].direction, "short")
        self.assertEqual((zones[0].low, zones[0].high), (19, 20))

    def test_body_filter_rejects_doji_middle(self):
        candles = [
            candle(0, 9, 10, 8, 9.5),
            candle(1, 11, 12, 10, 11.05),  # tiny body vs range
            candle(2, 11.5, 13, 11, 12.5),
        ]
        self.assertEqual(detect_fvg(candles, min_body_ratio=0.3), [])
        self.assertEqual(len(detect_fvg(candles, min_body_ratio=0.0)), 1)

    def test_no_gap_no_zone(self):
        candles = [
            candle(0, 9, 10, 8, 9.5),
            candle(1, 10, 11, 9.5, 10.8),
            candle(2, 10.5, 11.5, 9.9, 11),  # C.low overlaps A.high
        ]
        self.assertEqual(detect_fvg(candles, min_body_ratio=0.0), [])


class TestSwingsAndOrderBlocks(unittest.TestCase):
    def _zigzag(self, mids):
        return [candle(i, m, m + 1, m - 1, m) for i, m in enumerate(mids)]

    def test_swing_high_and_low(self):
        candles = self._zigzag([10, 11, 14, 11, 10, 8, 10, 11])
        self.assertIn(2, find_swing_highs(candles, 2, 2))
        self.assertIn(5, find_swing_lows(candles, 2, 2))

    def test_order_block_range_and_direction(self):
        # Swing low at index 3 (mid 8), window 2 -> confirmed at index 5.
        candles = self._zigzag([12, 11, 10, 8, 10, 11, 12, 13])
        zones = detect_order_blocks(candles, internal_window=2, swing_window=3)
        bullish = [z for z in zones if z.direction == "long"]
        self.assertTrue(bullish)
        zone = bullish[0]
        self.assertEqual(zone.kind, "ob_bull")
        self.assertEqual((zone.low, zone.high), (7, 9))  # pivot candle range
        self.assertEqual(zone.source_index, 3)
        self.assertGreater(zone.created_index, zone.source_index)  # no look-ahead

    def test_order_blocks_tagged_by_group(self):
        candles = self._zigzag([10, 13] * 15)  # many pivots at both scales
        zones = detect_order_blocks(candles, internal_window=1, swing_window=2)
        self.assertTrue(zones)
        self.assertTrue(all(z.group.startswith("ob_") for z in zones))
        # Detection returns every candidate; retention is the engine's job.
        self.assertGreater(len(zones), 8)


if __name__ == "__main__":
    unittest.main()
