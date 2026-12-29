import json
import tempfile
import unittest
from pathlib import Path

from smc_zone_backtester.config import StrategyConfig
from smc_zone_backtester.data import generate_synthetic, load_csv
from smc_zone_backtester.exceptions import ConfigError, DataError, ValidationError
from smc_zone_backtester.models import Candle, Zone


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        cfg = StrategyConfig()
        self.assertEqual(cfg.layers, 5)
        self.assertEqual(cfg.effective_layers, 5)

    def test_unknown_key_rejected(self):
        with self.assertRaises(ConfigError):
            StrategyConfig.from_dict({"levrage": 10})  # typo must not pass silently

    def test_out_of_range_values_rejected(self):
        for bad in ({"leverage": 0}, {"layers": 0}, {"max_layers": 21},
                    {"take_profit_roi": -1}, {"fvg_min_body_ratio": 2},
                    {"withdrawal_multiplier": 1.0},
                    {"enable_fvg": False, "enable_ob": False}):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                StrategyConfig.from_dict(bad)

    def test_json_file_round_trip_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "config.json"
            good.write_text(json.dumps({"layers": 3, "leverage": 5}))
            cfg = StrategyConfig.from_json_file(good)
            self.assertEqual((cfg.layers, cfg.leverage), (3, 5))

            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json")
            with self.assertRaises(ConfigError):
                StrategyConfig.from_json_file(bad)
            with self.assertRaises(ConfigError):
                StrategyConfig.from_json_file(Path(tmp) / "missing.json")


class TestModels(unittest.TestCase):
    def test_invalid_candle_rejected(self):
        with self.assertRaises(ValidationError):
            Candle("t", open=10, high=9, low=8, close=9.5)  # high < open
        with self.assertRaises(ValidationError):
            Candle("t", open=-1, high=9, low=8, close=9)

    def test_invalid_zone_rejected(self):
        with self.assertRaises(ValidationError):
            Zone(id="z", kind="fvg_bull", direction="long",
                 low=100, high=90, created_index=0, source_index=0)
        with self.assertRaises(ValidationError):
            Zone(id="z", kind="nope", direction="long",
                 low=90, high=100, created_index=0, source_index=0)


class TestCsvLoading(unittest.TestCase):
    def _write(self, tmp, text):
        path = Path(tmp) / "data.csv"
        path.write_text(text)
        return path

    def test_valid_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp,
                "timestamp,open,high,low,close,volume\n"
                "2024-01-01T00:00,100,101,99,100.5,10\n"
                "2024-01-01T01:00,100.5,102,100,101.5,12\n",
            )
            candles = load_csv(path)
            self.assertEqual(len(candles), 2)
            self.assertEqual(candles[1].close, 101.5)

    def test_missing_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, "timestamp,open,high,low\nt0,1,2,0.5\n")
            with self.assertRaises(DataError):
                load_csv(path)

    def test_non_numeric_and_invalid_ohlc(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "timestamp,open,high,low,close\nt0,abc,2,0.5,1\n")
            with self.assertRaises(DataError):
                load_csv(path)
            path = self._write(
                tmp, "timestamp,open,high,low,close\nt0,10,9,8,9.5\n")
            with self.assertRaises(DataError):  # high < open
                load_csv(path)

    def test_duplicate_timestamp_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp,
                "timestamp,open,high,low,close\n"
                "t0,10,11,9,10.5\nt0,10,11,9,10.5\n",
            )
            with self.assertRaises(DataError):
                load_csv(path)
            path = self._write(tmp, "timestamp,open,high,low,close\n")
            with self.assertRaises(DataError):
                load_csv(path)
            with self.assertRaises(DataError):
                load_csv(Path(tmp) / "missing.csv")


class TestSyntheticData(unittest.TestCase):
    def test_deterministic_per_seed(self):
        a = generate_synthetic(50, seed=7)
        b = generate_synthetic(50, seed=7)
        c = generate_synthetic(50, seed=8)
        self.assertEqual([x.close for x in a], [x.close for x in b])
        self.assertNotEqual([x.close for x in a], [x.close for x in c])
        for candle in a:  # every generated bar is a valid candle
            self.assertGreaterEqual(candle.high, max(candle.open, candle.close))
            self.assertLessEqual(candle.low, min(candle.open, candle.close))

    def test_invalid_arguments(self):
        with self.assertRaises(DataError):
            generate_synthetic(0)
        with self.assertRaises(DataError):
            generate_synthetic(10, start_price=0)


if __name__ == "__main__":
    unittest.main()
