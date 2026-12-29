"""Multi-symbol portfolio backtest: independent sleeves, honest aggregation.

Each symbol runs the zone engine on its own capital slice (weight x
total).  Sleeves never share margin, so a liquidation in one cannot be
hidden by profits in another -- the aggregate equity curve is the sum of
sleeve equities aligned by bar index (shorter series padded flat).
Correlation and contribution are reported so "diversification" is a
number, not a narrative.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field, replace

from ..config import StrategyConfig
from ..core.events import Event, EventBus, events_from_result
from ..engine import BacktestEngine, BacktestResult
from ..exceptions import ValidationError
from ..models import Candle


@dataclass
class SleeveResult:
    symbol: str
    weight: float
    capital: float
    result: BacktestResult

    @property
    def net_profit(self) -> float:
        return self.result.wallet.net_profit

    def to_dict(self) -> dict:
        return {"symbol": self.symbol, "weight": self.weight,
                "capital": self.capital, "net_profit": round(self.net_profit, 8),
                "trades": len(self.result.trades),
                "wallet": self.result.wallet.to_dict()}


@dataclass
class PortfolioResult:
    sleeves: dict[str, SleeveResult]
    equity_curve: list[float]
    initial_capital: float
    events: list[Event] = field(default_factory=list)

    @property
    def net_profit(self) -> float:
        return sum(s.net_profit for s in self.sleeves.values())

    @property
    def total_trades(self) -> int:
        return sum(len(s.result.trades) for s in self.sleeves.values())

    def max_drawdown(self) -> float:
        peak, worst = float("-inf"), 0.0
        for e in self.equity_curve:
            peak = max(peak, e)
            if peak > 0:
                worst = min(worst, e / peak - 1.0)
        return worst

    def contributions(self) -> dict[str, float]:
        total = sum(abs(s.net_profit) for s in self.sleeves.values()) or 1.0
        return {k: round(s.net_profit / total, 6)
                for k, s in sorted(self.sleeves.items())}

    def correlation_matrix(self) -> dict[str, dict[str, float]]:
        series = {k: _returns(s.result.equity_curve)
                  for k, s in self.sleeves.items()}
        return {a: {b: round(_corr(series[a], series[b]), 6) for b in series}
                for a in series}

    def diversification_ratio(self) -> float:
        """Weighted avg sleeve vol / portfolio vol (>1 = real diversification)."""
        port = _returns(self.equity_curve)
        if len(port) < 2 or statistics.pstdev(port) == 0:
            return 1.0
        wavg = 0.0
        for s in self.sleeves.values():
            r = _returns(s.result.equity_curve)
            wavg += s.weight * (statistics.pstdev(r) if len(r) > 1 else 0.0)
        return wavg / statistics.pstdev(port) if wavg else 1.0

    def to_dict(self) -> dict:
        return {"initial_capital": self.initial_capital,
                "net_profit": round(self.net_profit, 8),
                "return_pct": round(100 * self.net_profit / self.initial_capital, 6)
                if self.initial_capital else 0.0,
                "total_trades": self.total_trades,
                "max_drawdown": round(self.max_drawdown(), 6),
                "diversification_ratio": round(self.diversification_ratio(), 6),
                "contributions": self.contributions(),
                "correlation": self.correlation_matrix(),
                "sleeves": {k: s.to_dict() for k, s in sorted(self.sleeves.items())},
                "equity_curve": [round(e, 8) for e in self.equity_curve]}


def _returns(equity: list[float]) -> list[float]:
    return [(b - a) / a if a else 0.0 for a, b in zip(equity, equity[1:])]


def _corr(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 2:
        return 0.0
    a, b = a[:n], b[:n]
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0


def _normalise_weights(symbols: list[str],
                       weights: dict[str, float] | None) -> dict[str, float]:
    if weights is None:
        return {s: 1.0 / len(symbols) for s in symbols}
    unknown = set(weights) - set(symbols)
    if unknown:
        raise ValidationError(f"weights for unknown symbols: {sorted(unknown)}")
    if any(v < 0 for v in weights.values()):
        raise ValidationError("weights must be >= 0")
    total = sum(weights.get(s, 0.0) for s in symbols)
    if total <= 0:
        raise ValidationError("weights must sum to > 0")
    return {s: weights.get(s, 0.0) / total for s in symbols}


def run_portfolio(candles_by_symbol: dict[str, list[Candle]],
                  config: StrategyConfig | None = None, *,
                  weights: dict[str, float] | None = None,
                  configs: dict[str, StrategyConfig] | None = None,
                  initial_capital: float | None = None,
                  bus: EventBus | None = None) -> PortfolioResult:
    """Run one sleeve per symbol and aggregate. Deterministic, no shared margin."""
    if not candles_by_symbol:
        raise ValidationError("candles_by_symbol must not be empty")
    for sym, candles in candles_by_symbol.items():
        if not candles:
            raise ValidationError(f"no candles for {sym!r}")
    base = config or StrategyConfig()
    total_capital = initial_capital if initial_capital is not None else base.initial_capital
    if total_capital <= 0:
        raise ValidationError("initial_capital must be > 0")
    symbols = sorted(candles_by_symbol)
    w = _normalise_weights(symbols, weights)

    sleeves: dict[str, SleeveResult] = {}
    for sym in symbols:
        cfg = (configs or {}).get(sym, base)
        capital = total_capital * w[sym]
        if capital <= 0:  # zero-weight sleeve: still reported, never traded
            cfg = replace(cfg, initial_capital=1.0)
            result = BacktestResult([], _empty_wallet(), [], 0, 0)
        else:
            cfg = replace(cfg, initial_capital=capital)
            result = BacktestEngine(cfg).run(list(candles_by_symbol[sym]))
        sleeves[sym] = SleeveResult(sym, w[sym], capital, result)

    length = max(len(s.result.equity_curve) for s in sleeves.values())
    equity = []
    for i in range(length):
        total = 0.0
        for s in sleeves.values():
            curve = s.result.equity_curve
            total += curve[i] if i < len(curve) else (curve[-1] if curve else s.capital)
        equity.append(total)

    events: list[Event] = []
    for sym in symbols:
        events += events_from_result(sleeves[sym].result, symbol=sym)
    events.sort(key=lambda e: (e.index, e.symbol, e.kind))
    events.append(Event("portfolio", max(0, length - 1),
                        {"net_profit": sum(s.net_profit for s in sleeves.values()),
                         "symbols": symbols}))
    if bus is not None:
        events = bus.publish_many(events)
    return PortfolioResult(sleeves, equity, total_capital, events)


def _empty_wallet():
    from ..engine import Wallet
    return Wallet(1.0)
