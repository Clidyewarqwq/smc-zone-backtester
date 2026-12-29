import unittest
from smc_zone_backtester import StrategyConfig, generate_synthetic
from smc_zone_backtester.html_report import render_html_report
from smc_zone_backtester.models import Candle, Zone
from smc_zone_backtester.montecarlo import bootstrap_trades, shuffle_equity
from smc_zone_backtester.optimization import parameter_grid, walk_forward_optimize
from smc_zone_backtester.orderflow import (absorption_score, candle_delta, cumulative_delta,
    delta_divergence, detect_sweeps, displacement, liquidity_pools, swing_points)
from smc_zone_backtester.plugins import (Signal, get_plugin, list_plugins, register_plugin, run_plugins)
from smc_zone_backtester.report import build_report
from smc_zone_backtester.engine import BacktestEngine
from smc_zone_backtester.timeframe import ema, filter_zones_by_bias, htf_bias, mtf_confluence, resample
from smc_zone_backtester.validation import validate_candles

def flat(n=30, price=100.0):
    return [Candle(f"2024-01-01T{i:02d}:00:00+00:00", price, price+1, price-1, price, 100) for i in range(n)]

class TestTimeframe(unittest.TestCase):
    def test_resample_ohlcv(self):
        cs = generate_synthetic(10, seed=1); h = resample(cs, 5)
        self.assertEqual(len(h), 2); self.assertEqual(h[0].open, cs[0].open)
        self.assertEqual(h[0].close, cs[4].close); self.assertAlmostEqual(h[0].volume, sum(c.volume for c in cs[:5]))
    def test_resample_partial_and_bad_factor(self):
        cs = generate_synthetic(11, seed=1)
        self.assertEqual(len(resample(cs, 5)), 2); self.assertEqual(len(resample(cs, 5, drop_partial=False)), 3)
        with self.assertRaises(Exception): resample(cs, 0)
    def test_htf_bias_no_lookahead_first_block_neutral(self):
        cs = generate_synthetic(200, seed=2); b = htf_bias(cs, 10)
        self.assertEqual(len(b), 200); self.assertTrue(all(x == 0 for x in b[:10]))
        self.assertTrue(all(x in (-1, 0, 1) for x in b))
    def test_mtf_confluence_bounds(self):
        cs = generate_synthetic(300, seed=3); conf = mtf_confluence(cs, [4, 12])
        self.assertTrue(all(-1 <= c.score <= 1 for c in conf)); self.assertEqual(set(conf[-1].votes), {4, 12})
    def test_ema_and_zone_filter(self):
        self.assertEqual(len(ema([1, 2, 3], 2)), 3)
        z = Zone("z1", "fvg_bull", "long", 99, 101, 5, 3)
        self.assertEqual(filter_zones_by_bias([z], [0]*10), [z])
        self.assertEqual(filter_zones_by_bias([z], [-1]*10), [])

class TestOrderflow(unittest.TestCase):
    def test_delta_sign(self):
        up = Candle("t", 100, 101, 99, 101, 50); dn = Candle("t", 100, 101, 99, 99, 50)
        self.assertEqual(candle_delta(up), 50); self.assertEqual(candle_delta(dn), -50)
    def test_cvd_and_divergence_lengths(self):
        cs = generate_synthetic(80, seed=4)
        self.assertEqual(len(cumulative_delta(cs)), 80); self.assertEqual(len(delta_divergence(cs)), 80)
        self.assertEqual(len(absorption_score(cs)), 80); self.assertEqual(len(displacement(cs)), 80)
    def test_sweep_low_detected(self):
        cs = flat(25); cs.append(Candle("2024-01-02T00:00:00+00:00", 100, 100.5, 95, 100.2, 500))
        sweeps = detect_sweeps(cs, lookback=20)
        self.assertTrue(any(s.side == "low" and s.direction == "long" for s in sweeps))
    def test_sweep_high_detected(self):
        cs = flat(25); cs.append(Candle("2024-01-02T00:00:00+00:00", 100, 105, 99.5, 99.8, 500))
        self.assertTrue(any(s.side == "high" for s in detect_sweeps(cs, lookback=20)))
    def test_swings_and_pools(self):
        cs = generate_synthetic(200, seed=5); hi, lo = swing_points(cs, 5)
        self.assertTrue(hi and lo); self.assertIsInstance(liquidity_pools(cs), list)

class TestValidation(unittest.TestCase):
    def test_clean_synthetic_ok(self):
        r = validate_candles(generate_synthetic(200, seed=6)); self.assertGreater(r.score, 50); self.assertEqual(r.n_candles, 200)
    def test_duplicates_and_zero_volume_flagged(self):
        cs = flat(20); r = validate_candles(cs)
        self.assertEqual(r.zero_volume, 0)
        cs2 = [Candle("same", 100, 101, 99, 100, 0) for _ in range(10)]
        r2 = validate_candles(cs2); self.assertEqual(r2.duplicate_timestamps, 9); self.assertFalse(r2.ok)
    def test_gap_detected_and_strict_raises(self):
        cs = generate_synthetic(50, seed=7); del cs[25]
        self.assertTrue(validate_candles(cs).gaps)
        with self.assertRaises(Exception): validate_candles([Candle("same",100,101,99,100,0)]*10, strict=True)

class TestOptimisationMonteCarlo(unittest.TestCase):
    def test_grid(self): self.assertEqual(len(parameter_grid({"a": [1, 2], "b": [3, 4, 5]})), 6)
    def test_walk_forward(self):
        cs = generate_synthetic(600, seed=8)
        res = walk_forward_optimize(cs, StrategyConfig(), {"layers": [3, 5], "take_profit_roi": [0.3, 0.5]},
                                    train_size=300, test_size=100)
        self.assertEqual(len(res.folds), 3)
        self.assertIn("layers", res.param_stability); self.assertEqual(res.to_dict()["folds"][0]["candidates_evaluated"], 4)
    def test_bootstrap_deterministic_and_bounds(self):
        pnls = [100, -50, 80, -120, 200] * 10
        a = bootstrap_trades(pnls, n_simulations=200, block_size=3, seed=1)
        b = bootstrap_trades(pnls, n_simulations=200, block_size=3, seed=1)
        self.assertEqual(a, b); self.assertTrue(0 <= a.prob_ruin <= 1); self.assertLessEqual(a.final_equity_p5, a.final_equity_p95)
    def test_shuffle_preserves_total(self):
        eq = shuffle_equity([10, -5, 20], initial_capital=100); self.assertEqual(eq[-1], 125)

class TestPluginsHtml(unittest.TestCase):
    def test_builtins_registered_and_run(self):
        self.assertTrue({"sweep_reversal", "momentum_breakout", "mean_reversion"} <= set(list_plugins()))
        sigs = run_plugins(generate_synthetic(300, seed=9))
        self.assertTrue(all(isinstance(s, Signal) for s in sigs))
    def test_custom_plugin_and_duplicate_guard(self):
        class P:
            name = "test_plugin_x"
            def generate(self, candles): return [Signal(0, "long", self.name)]
        register_plugin(P())
        with self.assertRaises(Exception): register_plugin(P())
        self.assertEqual(get_plugin("test_plugin_x").name, "test_plugin_x")
    def test_html_report_escapes_and_charts(self):
        cs = generate_synthetic(300, seed=10); cfg = StrategyConfig()
        result = BacktestEngine(cfg).run(cs); report = build_report(result, cfg, len(cs))
        report["data_quality"] = validate_candles(cs).to_dict()
        html = render_html_report(report, result.equity_curve, title="<script>x</script>")
        self.assertIn("<svg", html); self.assertNotIn("<script>x", html); self.assertIn("Equity curve", html)

if __name__ == "__main__": unittest.main()
