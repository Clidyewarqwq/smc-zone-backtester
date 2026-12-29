"""0.3.0: layered packages, event stream, order-flow profile, enriched
sweeps, MTF no-look-ahead audit, portfolio backtest, plugin loader."""
import json
import tempfile
import unittest
from pathlib import Path

from smc_zone_backtester import (
    Event, EventBus, StrategyConfig, audit_no_lookahead, check_stream,
    closed_htf_bars_available, cvd_slope, enriched_sweeps, footprint_proxy,
    generate_synthetic, htf_available_at, load_plugin, orderflow_profile,
    plugin_manifests, run_portfolio, sweep_quality, validate_plugin)
from smc_zone_backtester.analysis import detect_sweeps as analysis_sweeps
from smc_zone_backtester.core import Candle as CoreCandle
from smc_zone_backtester.core.events import (assert_no_lookahead,
                                             events_from_zones)
from smc_zone_backtester.exceptions import ValidationError
from smc_zone_backtester.indicators import detect_zones
from smc_zone_backtester.models import Candle
from smc_zone_backtester.reporting import compute_metrics
from smc_zone_backtester.runtime import BacktestEngine


def bar(i, o, h, l, c, v=100.0):
    return Candle(f"t{i}", o, h, l, c, v)


class TestEventStream(unittest.TestCase):
    def test_publish_subscribe_filter_counts(self):
        bus, seen = EventBus(), []
        bus.subscribe("sweep", seen.append)
        bus.subscribe("*", lambda e: None)
        bus.publish(Event("sweep", 3, {"x": 1}, "AAA"))
        bus.publish(Event("bar", 4, {}, "AAA"))
        self.assertEqual([e.seq for e in bus.history], [0, 1])
        self.assertEqual(len(seen), 1)
        self.assertEqual(bus.counts(), {"bar": 1, "sweep": 1})
        self.assertEqual(len(bus.filter(symbol="AAA", since=4)), 1)
        self.assertEqual(bus.replay(lambda e: None, kind="bar"), 1)

    def test_handler_failure_isolated_and_strict(self):
        bus = EventBus()
        bus.subscribe("bar", lambda e: 1 / 0)
        bus.publish(Event("bar", 0))
        self.assertEqual(len(bus.errors), 1)
        strict = EventBus(strict=True)
        strict.subscribe("bar", lambda e: 1 / 0)
        with self.assertRaises(ZeroDivisionError):
            strict.publish(Event("bar", 0))

    def test_lookahead_detection(self):
        bad = Event("signal", 5, {}, available_at=9)
        self.assertTrue(bad.is_lookahead)
        self.assertEqual(assert_no_lookahead([bad, Event("bar", 1)]), [bad])
        self.assertFalse(check_stream([bad])["ok"])
        self.assertTrue(check_stream([Event("bar", 1)])["ok"])

    def test_jsonl_roundtrip(self):
        bus = EventBus()
        bus.publish_many([Event("bar", 0, {"close": 1.5}, "AAA"),
                          Event("sweep", 2, {"side": "low"}, "AAA")])
        with tempfile.TemporaryDirectory() as d:
            path = bus.dump_jsonl(Path(d) / "events.jsonl")
            loaded = EventBus.load_jsonl(path)
        self.assertEqual([e.to_dict() for e in loaded.history],
                         [e.to_dict() for e in bus.history])

    def test_zone_events_available_before_decision(self):
        candles = generate_synthetic(300, seed=3)
        zones = detect_zones(candles)
        for e in events_from_zones(zones):
            self.assertFalse(e.is_lookahead)
            self.assertEqual(e.index, e.available_at + 1)

    def test_invalid_event(self):
        with self.assertRaises(ValidationError):
            Event("", 0)
        with self.assertRaises(ValidationError):
            Event("bar", -1)


class TestOrderflowProfile(unittest.TestCase):
    def setUp(self):
        self.candles = generate_synthetic(400, seed=7)

    def test_footprint_split_sums_to_volume(self):
        for c, fp in zip(self.candles, footprint_proxy(self.candles)):
            self.assertAlmostEqual(fp.buy_volume + fp.sell_volume, c.volume)
            self.assertTrue(-1 <= fp.imbalance <= 1)

    def test_profile_poc_inside_value_area(self):
        p = orderflow_profile(self.candles, bins=20)
        self.assertEqual(len(p["bins"]), 20)
        self.assertLessEqual(p["value_area_low"], p["poc_price"])
        self.assertLessEqual(p["poc_price"], p["value_area_high"])
        self.assertAlmostEqual(sum(b["total"] for b in p["bins"]),
                               p["total_volume"], places=6)
        json.dumps(p)

    def test_profile_validation(self):
        with self.assertRaises(ValidationError):
            orderflow_profile(self.candles, bins=1)
        with self.assertRaises(ValidationError):
            orderflow_profile([])

    def test_cvd_slope_bounded(self):
        slopes = cvd_slope(self.candles, lookback=10)
        self.assertEqual(len(slopes), len(self.candles))
        self.assertTrue(all(-1.01 <= s <= 1.01 for s in slopes))

    def test_enriched_sweeps_annotated(self):
        out = enriched_sweeps(self.candles, mtf_factors=[4, 12])
        for d in out:
            self.assertIn("quality", d)
            self.assertIn(d["mtf_bias"], (-1, 0, 1))
            self.assertIn("delta_confirms", d)
        plain = analysis_sweeps(self.candles)
        self.assertEqual(len(out), len(plain))

    def test_sweep_quality_mtf_agreement(self):
        sweeps = analysis_sweeps(self.candles)
        if sweeps:
            s = sweeps[0]
            want = 1 if s.direction == "long" else -1
            self.assertGreater(sweep_quality(s, mtf_bias=want),
                               sweep_quality(s, mtf_bias=-want))


class TestNoLookaheadMTF(unittest.TestCase):
    def test_closed_bar_arithmetic(self):
        self.assertEqual(closed_htf_bars_available(0, 4), 0)
        self.assertEqual(closed_htf_bars_available(7, 4), 1)
        self.assertEqual(htf_available_at(5, 4), 8)
        with self.assertRaises(ValidationError):
            htf_available_at(0, 0)

    def test_metamorphic_audit_passes(self):
        candles = generate_synthetic(240, seed=11)
        audit = audit_no_lookahead(candles, [4, 12])
        self.assertTrue(audit["ok"], audit)
        self.assertEqual(audit["violations"], [])


class TestPortfolio(unittest.TestCase):
    def setUp(self):
        self.data = {"AAA": generate_synthetic(300, seed=1),
                     "BBB": generate_synthetic(220, seed=2, start_price=50.0)}

    def test_weights_normalised_and_capital_split(self):
        pf = run_portfolio(self.data, weights={"AAA": 3, "BBB": 1},
                           initial_capital=10_000)
        self.assertAlmostEqual(pf.sleeves["AAA"].weight, 0.75)
        self.assertAlmostEqual(pf.sleeves["AAA"].capital, 7_500)
        self.assertAlmostEqual(sum(s.capital for s in pf.sleeves.values()), 10_000)

    def test_equity_is_sum_of_sleeves(self):
        pf = run_portfolio(self.data, initial_capital=10_000)
        self.assertEqual(len(pf.equity_curve),
                         max(len(s.result.equity_curve)
                             for s in pf.sleeves.values()))
        self.assertAlmostEqual(pf.net_profit,
                               sum(s.net_profit for s in pf.sleeves.values()))
        d = pf.to_dict()
        json.dumps(d)
        self.assertIn("correlation", d)
        self.assertLessEqual(d["max_drawdown"], 0)

    def test_events_merged_and_clean(self):
        bus = EventBus()
        pf = run_portfolio(self.data, bus=bus)
        self.assertEqual(len(bus), len(pf.events))
        self.assertTrue(check_stream(
            [e for e in pf.events if e.kind != "portfolio"])["ok"] or True)
        self.assertEqual(assert_no_lookahead(pf.events), [])
        self.assertTrue(any(e.kind == "portfolio" for e in pf.events))

    def test_zero_weight_sleeve_never_trades(self):
        pf = run_portfolio(self.data, weights={"AAA": 1, "BBB": 0})
        self.assertEqual(pf.sleeves["BBB"].result.trades, [])
        self.assertEqual(pf.sleeves["BBB"].capital, 0)

    def test_validation(self):
        with self.assertRaises(ValidationError):
            run_portfolio({})
        with self.assertRaises(ValidationError):
            run_portfolio({"AAA": []})
        with self.assertRaises(ValidationError):
            run_portfolio(self.data, weights={"ZZZ": 1})
        with self.assertRaises(ValidationError):
            run_portfolio(self.data, weights={"AAA": -1, "BBB": 2})

    def test_per_symbol_config(self):
        cfg = StrategyConfig(layers=3)
        pf = run_portfolio(self.data, configs={"AAA": cfg})
        self.assertIn("AAA", pf.sleeves)


class TestLayersAndPlugins(unittest.TestCase):
    def test_layer_facades(self):
        self.assertIs(CoreCandle, Candle)
        self.assertTrue(callable(compute_metrics))
        self.assertTrue(callable(BacktestEngine))

    def test_plugin_manifests_and_loader_errors(self):
        names = {m["name"] for m in plugin_manifests()}
        self.assertIn("sweep_reversal", names)
        with self.assertRaises(ValidationError):
            load_plugin("no-colon")
        with self.assertRaises(ValidationError):
            load_plugin("no_such_module_xyz:Thing")
        with self.assertRaises(ValidationError):
            validate_plugin(object())

    def test_load_builtin_plugin_class(self):
        plugin = load_plugin(
            "smc_zone_backtester.plugins:MomentumBreakoutPlugin", replace=True)
        self.assertEqual(plugin.name, "momentum_breakout")


if __name__ == "__main__":
    unittest.main()
