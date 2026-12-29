import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from smc_zone_backtester.cli import main


class TestCli(unittest.TestCase):
    def test_backtest_synthetic_writes_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            with redirect_stdout(io.StringIO()) as stdout:
                code = main(["backtest", "--synthetic", "300", "--seed", "42",
                             "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertIn("trades=", stdout.getvalue())
            report = json.loads(out.read_text())
            self.assertEqual(report["candles"], 300)
            self.assertIn("metrics", report)
            self.assertIn("wallet", report)
            self.assertIn("by_filled_layers", report["metrics"])

    def test_backtest_synthetic_writes_markdown_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.md"
            with redirect_stdout(io.StringIO()):
                code = main(["backtest", "--synthetic", "200", "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertIn("# SMC Zone Backtest Report", out.read_text())

    def test_zones_command(self):
        with redirect_stdout(io.StringIO()) as stdout:
            code = main(["zones", "--synthetic", "300", "--seed", "42"])
        self.assertEqual(code, 0)
        self.assertIn("total zones:", stdout.getvalue())

    def test_missing_csv_returns_error_code(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(["backtest", "--csv", "/nonexistent/data.csv"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
