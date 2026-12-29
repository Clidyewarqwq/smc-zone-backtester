import unittest

from smc_zone_backtester.metrics import (
    by_filled_layers,
    by_trend_strength,
    compute_metrics,
    expectancy,
    max_drawdown,
    profit_factor,
    sharpe_ratio,
    win_rate,
)
from smc_zone_backtester.models import Trade


def trade(pnl, filled=1, trend=0.0, reason="take_profit"):
    return Trade(
        id=1, zone_id="z", zone_kind="fvg_bull", direction="long",
        entry_index=0, exit_index=1, avg_entry_price=100.0,
        exit_price=100.0 + pnl, lots=1.0, filled_layers=filled,
        total_layers=5, pnl=pnl, exit_reason=reason, trend_strength=trend,
    )


class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.trades = [trade(10), trade(-5), trade(20), trade(-5)]

    def test_win_rate_and_expectancy(self):
        self.assertEqual(win_rate(self.trades), 0.5)
        self.assertEqual(expectancy(self.trades), 5.0)
        self.assertEqual(win_rate([]), 0.0)
        self.assertEqual(expectancy([]), 0.0)

    def test_profit_factor(self):
        self.assertEqual(profit_factor(self.trades), 3.0)  # 30 / 10
        self.assertEqual(profit_factor([trade(-1)]), 0.0)

    def test_sharpe_ratio(self):
        self.assertEqual(sharpe_ratio([0.01]), 0.0)          # too short
        self.assertEqual(sharpe_ratio([0.01, 0.01]), 0.0)    # zero variance
        self.assertGreater(sharpe_ratio([0.02, -0.01, 0.03, 0.0]), 0)
        self.assertLess(sharpe_ratio([-0.02, 0.01, -0.03, 0.0]), 0)

    def test_max_drawdown(self):
        dd_abs, dd_frac = max_drawdown([100, 120, 90, 110, 60])
        self.assertEqual(dd_abs, 60)          # peak 120 -> trough 60
        self.assertAlmostEqual(dd_frac, 0.5)
        self.assertEqual(max_drawdown([]), (0.0, 0.0))
        self.assertEqual(max_drawdown([100, 110, 120]), (0.0, 0.0))

    def test_grouping_by_filled_layers(self):
        trades = [trade(10, filled=1), trade(-30, filled=5), trade(-10, filled=5)]
        groups = by_filled_layers(trades)
        self.assertEqual(groups["1"]["win_rate"], 1.0)
        self.assertEqual(groups["5"]["trades"], 2)
        self.assertEqual(groups["5"]["total_pnl"], -40)
        self.assertEqual(groups["5"]["expectancy"], -20)

    def test_grouping_by_trend_strength(self):
        trades = [trade(10, trend=0.001), trade(5, trend=0.02), trade(-50, trend=0.08)]
        groups = by_trend_strength(trades)
        self.assertEqual(groups["weak"]["total_pnl"], 10)
        self.assertEqual(groups["medium"]["total_pnl"], 5)
        self.assertEqual(groups["strong"]["total_pnl"], -50)

    def test_compute_metrics_shape(self):
        metrics = compute_metrics(self.trades, [10_000, 10_100, 9_900], 10_000)
        self.assertEqual(metrics["total_trades"], 4)
        self.assertEqual(metrics["liquidations"], 0)
        self.assertIn("by_filled_layers", metrics)
        self.assertIn("by_trend_strength", metrics)
        # No losses -> profit factor is infinite, serialised as None.
        self.assertIsNone(compute_metrics([trade(5)])["profit_factor"])


if __name__ == "__main__":
    unittest.main()
