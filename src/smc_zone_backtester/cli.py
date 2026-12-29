"""Command-line interface.

Examples
--------
    smc-backtest backtest --synthetic 500 --seed 42 --out report.json
    smc-backtest backtest --csv data.csv --config examples/config.json --out report.md
    smc-backtest zones --csv data.csv
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import StrategyConfig
from .data import generate_synthetic, load_csv
from .engine import BacktestEngine
from .exceptions import SMCError
from .indicators import detect_zones
from .models import Candle
from .report import build_report, render_markdown

logger = logging.getLogger(__name__)


def _add_data_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--csv", metavar="PATH", help="OHLCV CSV file")
    group.add_argument("--synthetic", metavar="N", type=int,
                       help="generate N synthetic candles")
    parser.add_argument("--seed", type=int, default=42,
                        help="synthetic data seed (default: 42)")
    parser.add_argument("--config", metavar="PATH", help="strategy config JSON")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smc-backtest",
        description="Backtest the SMC layered-zone (FVG / order block) strategy.",
    )
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_backtest = sub.add_parser("backtest", help="run a backtest")
    _add_data_args(p_backtest)
    p_backtest.add_argument("--out", metavar="PATH",
                            help="report path (.json or .md); default: stdout JSON")

    p_zones = sub.add_parser("zones", help="list detected zones without trading")
    _add_data_args(p_zones)
    p_zones.add_argument("--out", metavar="PATH", help="write zones JSON to PATH")
    return parser


def _load_candles(args: argparse.Namespace) -> list[Candle]:
    if args.csv:
        return load_csv(args.csv)
    return generate_synthetic(n=args.synthetic, seed=args.seed)


def _load_config(args: argparse.Namespace) -> StrategyConfig:
    if args.config:
        return StrategyConfig.from_json_file(args.config)
    return StrategyConfig()


def cmd_backtest(args: argparse.Namespace) -> int:
    candles = _load_candles(args)
    config = _load_config(args)
    result = BacktestEngine(config).run(candles)
    report = build_report(result, config, len(candles))

    if args.out:
        out = Path(args.out)
        if out.suffix.lower() == ".md":
            out.write_text(render_markdown(report), encoding="utf-8")
        elif out.suffix.lower() == ".json":
            out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        else:
            raise SMCError(f"--out must end in .json or .md, got {args.out!r}")
        print(f"report written to {out}")
    m, w = report["metrics"], report["wallet"]
    print(
        f"candles={len(candles)} zones={report['zones_total']} "
        f"touched={report['zones_touched']} trades={m['total_trades']} "
        f"win_rate={m['win_rate']:.2%} expectancy={m['expectancy']:.2f} "
        f"net_profit={w['net_profit']:.2f} liquidations={m['liquidations']}"
    )
    return 0


def cmd_zones(args: argparse.Namespace) -> int:
    candles = _load_candles(args)
    config = _load_config(args)
    zones = detect_zones(
        candles,
        enable_fvg=config.enable_fvg,
        enable_ob=config.enable_ob,
        fvg_min_body_ratio=config.fvg_min_body_ratio,
        ob_internal_window=config.ob_internal_window,
        ob_swing_window=config.ob_swing_window,
    )
    payload = [z.to_dict() for z in zones]
    if args.out:
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"{len(zones)} zones written to {args.out}")
    else:
        for zone in zones:
            print(
                f"{zone.id:24s} {zone.direction:5s} "
                f"[{zone.low:.6f}, {zone.high:.6f}] created@{zone.created_index}"
            )
        print(f"total zones: {len(zones)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        if args.command == "backtest":
            return cmd_backtest(args)
        return cmd_zones(args)
    except SMCError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
