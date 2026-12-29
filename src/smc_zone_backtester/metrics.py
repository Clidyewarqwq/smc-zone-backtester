"""Performance metrics, including breakdowns by layers and trend strength.

The grouped breakdowns exist because the known failure mode of this
strategy family is the fully-filled position in a strong trend: if most
losses sit in the highest filled-layer bucket or the strong-trend
bucket, the headline win rate is hiding the real risk.
"""

from __future__ import annotations

import math
import statistics

from .models import Trade


def win_rate(trades: list[Trade]) -> float:
    if not trades:
        return 0.0
    return sum(1 for t in trades if t.pnl > 0) / len(trades)


def expectancy(trades: list[Trade]) -> float:
    """Mean PnL per trade."""
    if not trades:
        return 0.0
    return sum(t.pnl for t in trades) / len(trades)


def profit_factor(trades: list[Trade]) -> float:
    gains = sum(t.pnl for t in trades if t.pnl > 0)
    losses = -sum(t.pnl for t in trades if t.pnl < 0)
    if losses == 0:
        return math.inf if gains > 0 else 0.0
    return gains / losses


def sharpe_ratio(returns: list[float], periods_per_year: int = 252) -> float:
    """Annualised Sharpe of a return series (0 when undefined)."""
    if len(returns) < 2:
        return 0.0
    sd = statistics.pstdev(returns)
    if sd == 0:
        return 0.0
    return statistics.fmean(returns) / sd * math.sqrt(periods_per_year)


def max_drawdown(equity_curve: list[float]) -> tuple[float, float]:
    """Return (absolute, fractional) maximum peak-to-trough drawdown."""
    peak = -math.inf
    worst_abs = 0.0
    worst_frac = 0.0
    for value in equity_curve:
        peak = max(peak, value)
        dd = peak - value
        if dd > worst_abs:
            worst_abs = dd
            worst_frac = dd / peak if peak > 0 else 0.0
    return worst_abs, worst_frac


def _group_stats(trades: list[Trade]) -> dict:
    return {
        "trades": len(trades),
        "win_rate": round(win_rate(trades), 6),
        "total_pnl": round(sum(t.pnl for t in trades), 8),
        "expectancy": round(expectancy(trades), 8),
    }


def by_filled_layers(trades: list[Trade]) -> dict[str, dict]:
    """Group stats keyed by the exact number of filled layers."""
    groups: dict[str, list[Trade]] = {}
    for trade in trades:
        groups.setdefault(str(trade.filled_layers), []).append(trade)
    return {k: _group_stats(groups[k]) for k in sorted(groups, key=int)}


def trend_bucket(strength: float) -> str:
    if strength < 0.01:
        return "weak"
    if strength < 0.03:
        return "medium"
    return "strong"


def by_trend_strength(trades: list[Trade]) -> dict[str, dict]:
    """Group stats by trend strength at entry: weak / medium / strong."""
    groups: dict[str, list[Trade]] = {}
    for trade in trades:
        groups.setdefault(trend_bucket(trade.trend_strength), []).append(trade)
    return {k: _group_stats(groups[k]) for k in ("weak", "medium", "strong") if k in groups}


def compute_metrics(
    trades: list[Trade],
    equity_curve: list[float] | None = None,
    initial_capital: float = 10_000.0,
) -> dict:
    """Headline metrics plus layer/trend breakdowns, JSON-serialisable."""
    returns = [t.pnl / initial_capital for t in trades] if initial_capital else []
    dd_abs, dd_frac = max_drawdown(equity_curve or [])
    pf = profit_factor(trades)
    return {
        "total_trades": len(trades),
        "win_rate": round(win_rate(trades), 6),
        "expectancy": round(expectancy(trades), 8),
        "total_pnl": round(sum(t.pnl for t in trades), 8),
        "profit_factor": None if math.isinf(pf) else round(pf, 6),
        "sharpe_ratio": round(sharpe_ratio(returns), 6),
        "max_drawdown": round(dd_abs, 8),
        "max_drawdown_pct": round(dd_frac, 6),
        "liquidations": sum(1 for t in trades if t.exit_reason == "liquidation"),
        "by_filled_layers": by_filled_layers(trades),
        "by_trend_strength": by_trend_strength(trades),
    }
