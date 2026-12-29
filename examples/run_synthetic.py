"""Run the strategy on seeded synthetic data and print a summary.

Works without installation: it adds ``src/`` to ``sys.path`` itself.

    python examples/run_synthetic.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from smc_zone_backtester import (  # noqa: E402
    BacktestEngine,
    StrategyConfig,
    compute_metrics,
    generate_synthetic,
)


def main() -> None:
    config = StrategyConfig.from_json_file(
        Path(__file__).with_name("config.json")
    )
    candles = generate_synthetic(n=1000, seed=42)
    result = BacktestEngine(config).run(candles)
    metrics = compute_metrics(result.trades, result.equity_curve,
                              config.initial_capital)

    print(f"candles          : {len(candles)}")
    print(f"zones / touched  : {result.zones_total} / {result.zones_touched}")
    print(f"trades           : {metrics['total_trades']}")
    print(f"win rate         : {metrics['win_rate']:.2%}")
    print(f"expectancy       : {metrics['expectancy']:.2f}")
    print(f"max drawdown     : {metrics['max_drawdown']:.2f} "
          f"({metrics['max_drawdown_pct']:.2%})")
    print(f"liquidations     : {metrics['liquidations']}")
    print(f"net profit       : {result.wallet.net_profit:.2f}")
    print("\nby filled layers (watch the fully-filled bucket):")
    for layers, stats in metrics["by_filled_layers"].items():
        print(f"  {layers} layer(s): {stats['trades']} trades, "
              f"win rate {stats['win_rate']:.2%}, PnL {stats['total_pnl']:.2f}")


if __name__ == "__main__":
    main()
