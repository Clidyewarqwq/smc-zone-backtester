"""Report rendering: machine-readable JSON dict and human Markdown."""

from __future__ import annotations

from .config import StrategyConfig
from .engine import BacktestResult
from .metrics import compute_metrics


def build_report(result: BacktestResult, config: StrategyConfig, candles: int) -> dict:
    return {
        "candles": candles,
        "config": config.to_dict(),
        "zones_total": result.zones_total,
        "zones_touched": result.zones_touched,
        "wallet": result.wallet.to_dict(),
        "metrics": compute_metrics(
            result.trades, result.equity_curve, config.initial_capital
        ),
        "trades": [t.to_dict() for t in result.trades],
    }


def render_markdown(report: dict) -> str:
    m = report["metrics"]
    w = report["wallet"]
    lines = [
        "# SMC Zone Backtest Report",
        "",
        f"- Candles: {report['candles']}",
        f"- Zones detected / touched: {report['zones_total']} / {report['zones_touched']}",
        f"- Trades: {m['total_trades']}",
        f"- Win rate: {m['win_rate']:.2%}",
        f"- Expectancy per trade: {m['expectancy']:.2f}",
        f"- Total PnL (closed trades): {m['total_pnl']:.2f}",
        f"- Profit factor: {m['profit_factor']}",
        f"- Sharpe ratio (per-trade, annualised): {m['sharpe_ratio']}",
        f"- Max drawdown: {m['max_drawdown']:.2f} ({m['max_drawdown_pct']:.2%})",
        f"- Liquidations: {m['liquidations']}",
        "",
        "## Wallet",
        "",
        f"- Principal: {w['principal']:.2f}",
        f"- Balance: {w['balance']:.2f}",
        f"- Total withdrawn: {w['total_withdrawn']:.2f} ({w['withdrawals']}x)",
        f"- Total replenished: {w['total_replenished']:.2f}",
        f"- Net profit: {w['net_profit']:.2f}",
        "",
        "## By filled layers",
        "",
        "| Filled layers | Trades | Win rate | Total PnL | Expectancy |",
        "|---|---|---|---|---|",
    ]
    for layers, stats in m["by_filled_layers"].items():
        lines.append(
            f"| {layers} | {stats['trades']} | {stats['win_rate']:.2%} "
            f"| {stats['total_pnl']:.2f} | {stats['expectancy']:.2f} |"
        )
    lines += [
        "",
        "## By trend strength at entry",
        "",
        "| Trend | Trades | Win rate | Total PnL | Expectancy |",
        "|---|---|---|---|---|",
    ]
    for bucket, stats in m["by_trend_strength"].items():
        lines.append(
            f"| {bucket} | {stats['trades']} | {stats['win_rate']:.2%} "
            f"| {stats['total_pnl']:.2f} | {stats['expectancy']:.2f} |"
        )
    lines += [
        "",
        "> Past backtest performance does not predict future results. "
        "See `docs/overfitting.md` before trusting any parameter set.",
        "",
    ]
    return "\n".join(lines)
