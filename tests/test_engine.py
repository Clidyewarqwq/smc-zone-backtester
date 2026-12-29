import unittest

from smc_zone_backtester.config import StrategyConfig
from smc_zone_backtester.engine import (
    BacktestEngine,
    Wallet,
    compute_layers,
    is_liquidated,
    layer_prices,
    margin_required,
    take_profit_price,
)
from smc_zone_backtester.models import Candle, Zone


def candle(i, open_, high, low, close):
    return Candle(timestamp=f"t{i}", open=open_, high=high, low=low, close=close)


def config(**overrides):
    base = dict(
        initial_capital=10_000.0, leverage=10.0, contract_multiplier=1.0,
        lot_per_layer=1.0, layers=5, max_layers=20, take_profit_roi=0.5,
        fee_rate=0.0, slippage_bps=0.0, funding_rate_per_candle=0.0,
    )
    base.update(overrides)
    return StrategyConfig(**base)


def long_zone(zid="z1", low=90.0, high=100.0, created=0):
    return Zone(id=zid, kind="fvg_bull", direction="long",
                low=low, high=high, created_index=created, source_index=created)


class TestLayerMath(unittest.TestCase):
    def test_layers_default_and_cap(self):
        self.assertEqual(compute_layers(config()), 5)
        self.assertEqual(compute_layers(config(layers=50)), 20)  # hard cap
        self.assertEqual(compute_layers(config(layers=3, max_layers=2)), 2)

    def test_layer_prices_evenly_spaced_nearest_first(self):
        self.assertEqual(layer_prices(long_zone(), 5),
                         [100.0, 97.5, 95.0, 92.5, 90.0])
        short = Zone(id="s", kind="fvg_bear", direction="short",
                     low=90, high=100, created_index=0, source_index=0)
        self.assertEqual(layer_prices(short, 5), [90.0, 92.5, 95.0, 97.5, 100.0])
        self.assertEqual(layer_prices(long_zone(), 1), [95.0])

    def test_margin_and_take_profit_price(self):
        # margin = lots * multiplier * avg / leverage = 2*1*100/10 = 20
        self.assertEqual(margin_required(2, 1, 100, 10), 20)
        # target = 20 * 0.5 = 10 over qty 2 -> +5 for a long
        self.assertEqual(take_profit_price("long", 100, 2, 1, 10, 0.5), 105)
        self.assertEqual(take_profit_price("short", 100, 2, 1, 10, 0.5), 95)

    def test_is_liquidated(self):
        self.assertTrue(is_liquidated(-100, 100))
        self.assertTrue(is_liquidated(-150, 100))
        self.assertFalse(is_liquidated(-99, 100))
        self.assertFalse(is_liquidated(50, 100))


class TestEngineTrades(unittest.TestCase):
    def test_probe_fill_then_take_profit_single_layer(self):
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 102, 103, 99, 101),   # touches zone, fills layer 1 @100
            candle(2, 101, 106, 100, 105),  # TP = 100 + 5 = 105 reached
        ]
        result = BacktestEngine(config()).run(candles, zones=[long_zone()])
        self.assertEqual(len(result.trades), 1)
        trade = result.trades[0]
        self.assertEqual(trade.filled_layers, 1)
        self.assertEqual(trade.exit_reason, "take_profit")
        self.assertAlmostEqual(trade.pnl, 5.0)
        self.assertEqual(result.zones_touched, 1)

    def test_all_layers_fill_on_deep_move(self):
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 96, 96.5, 89, 90),    # sweeps the whole zone: 5 layers
            candle(2, 95, 101, 94, 100),    # TP for avg 95 is 99.75
        ]
        result = BacktestEngine(config()).run(candles, zones=[long_zone()])
        self.assertEqual(len(result.trades), 1)
        trade = result.trades[0]
        self.assertEqual(trade.filled_layers, 5)
        self.assertAlmostEqual(trade.avg_entry_price, 95.0)
        self.assertEqual(trade.exit_reason, "take_profit")
        self.assertAlmostEqual(trade.pnl, 23.75)

    def test_first_touch_invalidates_and_cancels_other_zones(self):
        zone_a = long_zone("a", 90, 100)
        zone_b = long_zone("b", 80, 85)
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 102, 103, 99, 101),   # touches A -> B probe cancelled
            candle(2, 101, 106, 100, 105),  # A trade takes profit
            candle(3, 86, 87, 82, 84),      # would touch B, but B is dead
            candle(4, 84, 95, 83, 94),      # ... and A never re-arms
        ]
        result = BacktestEngine(config()).run(candles, zones=[zone_a, zone_b])
        self.assertEqual(len(result.trades), 1)
        self.assertTrue(zone_a.touched and zone_a.invalidated)
        self.assertTrue(zone_b.invalidated)
        self.assertEqual(result.zones_touched, 1)

    def test_short_trade_take_profit(self):
        zone = Zone(id="s", kind="fvg_bear", direction="short",
                    low=90, high=100, created_index=0, source_index=0)
        candles = [
            candle(0, 85, 86, 84, 85),
            candle(1, 88, 91, 87, 89),   # fills first short layer @90
            candle(2, 89, 90, 84, 85),   # TP = 90 - 4.5 = 85.5 reached
        ]
        result = BacktestEngine(config()).run(candles, zones=[zone])
        self.assertEqual(len(result.trades), 1)
        self.assertEqual(result.trades[0].exit_reason, "take_profit")
        self.assertAlmostEqual(result.trades[0].pnl, 4.5)

    def test_liquidation_and_wallet_replenishment(self):
        cfg = config(initial_capital=100.0, layers=1, lot_per_layer=10.0)
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 96, 97, 94, 95),    # fills the single layer @95 (mid)
            candle(2, 90, 91, 80, 82),    # floating loss 150 >= equity 100
        ]
        result = BacktestEngine(cfg).run(candles, zones=[long_zone()])
        self.assertEqual(len(result.trades), 1)
        trade = result.trades[0]
        self.assertEqual(trade.exit_reason, "liquidation")
        self.assertAlmostEqual(trade.exit_price, 85.0)  # 95 - 100/10
        self.assertAlmostEqual(trade.pnl, -100.0)
        self.assertEqual(result.wallet.liquidations, 1)
        self.assertAlmostEqual(result.wallet.total_replenished, 100.0)
        self.assertAlmostEqual(result.wallet.balance, 100.0)  # restored
        self.assertAlmostEqual(result.wallet.net_profit, -100.0)

    def test_withdrawal_resets_balance_to_principal(self):
        cfg = config(initial_capital=100.0, layers=1, lot_per_layer=10.0,
                     take_profit_roi=2.0, withdrawal_multiplier=2.0)
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 96, 97, 94, 95),     # fill @95, margin 95, target 190
            candle(2, 100, 115, 99, 114),  # TP = 95 + 19 = 114
        ]
        result = BacktestEngine(cfg).run(candles, zones=[long_zone()])
        self.assertAlmostEqual(result.trades[0].pnl, 190.0)
        self.assertEqual(result.wallet.withdrawals, 1)
        self.assertAlmostEqual(result.wallet.total_withdrawn, 190.0)
        self.assertAlmostEqual(result.wallet.balance, 100.0)
        self.assertAlmostEqual(result.wallet.net_profit, 190.0)

    def test_fees_slippage_and_funding_reduce_pnl(self):
        cfg = config(fee_rate=0.001, slippage_bps=10.0,
                     funding_rate_per_candle=0.001)
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 102, 103, 99, 101),
            candle(2, 101, 104, 100, 103),  # held: funding accrues
            candle(3, 103, 107, 102, 106),  # TP reached
        ]
        result = BacktestEngine(cfg).run(candles, zones=[long_zone()])
        trade = result.trades[0]
        self.assertGreater(trade.fees, 0)
        self.assertGreater(trade.funding, 0)
        self.assertLess(trade.pnl, 5.0)  # gross TP profit was 5 before costs

    def test_open_position_closed_at_end_of_data(self):
        candles = [
            candle(0, 105, 106, 104, 105),
            candle(1, 102, 103, 99, 101),
            candle(2, 101, 102, 100, 101),  # never reaches TP 105
        ]
        result = BacktestEngine(config()).run(candles, zones=[long_zone()])
        self.assertEqual(len(result.trades), 1)
        self.assertEqual(result.trades[0].exit_reason, "end_of_data")
        self.assertAlmostEqual(result.trades[0].exit_price, 101.0)


class TestObRetention(unittest.TestCase):
    def test_only_most_recent_ob_zones_stay_live_per_group(self):
        # 7 untouched OB zones in one group, ob_keep=5: oldest 2 expire.
        zones = [
            Zone(id=f"ob{i}", kind="ob_bull", direction="long",
                 low=10.0 + i, high=11.0 + i, created_index=0,
                 source_index=i, group="ob_bull_int")
            for i in range(7)
        ]
        candles = [candle(i, 105, 106, 104, 105) for i in range(3)]
        result = BacktestEngine(config(ob_keep=5)).run(candles, zones=zones)
        self.assertEqual(result.trades, [])
        expired = [z.id for z in zones if z.invalidated]
        self.assertEqual(expired, ["ob0", "ob1"])
        self.assertEqual(sum(1 for z in zones if not z.invalidated), 5)


class TestWallet(unittest.TestCase):
    def test_withdrawal_trigger(self):
        wallet = Wallet(principal=100.0, withdrawal_multiplier=2.0)
        wallet.apply_pnl(50.0)
        self.assertEqual(wallet.maybe_withdraw(), 0.0)  # 150 < 200 trigger
        wallet.apply_pnl(100.0)
        self.assertEqual(wallet.maybe_withdraw(), 150.0)
        self.assertEqual(wallet.balance, 100.0)
        self.assertEqual(wallet.net_profit, 150.0)

    def test_replenishment_accounting(self):
        wallet = Wallet(principal=100.0)
        wallet.apply_pnl(-100.0)
        wallet.replenish_after_liquidation()
        self.assertEqual(wallet.balance, 100.0)
        self.assertEqual(wallet.total_replenished, 100.0)
        self.assertEqual(wallet.net_profit, -100.0)


if __name__ == "__main__":
    unittest.main()
