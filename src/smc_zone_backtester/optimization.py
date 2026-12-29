"""Walk-forward parameter optimisation with an out-of-sample audit trail.

Parameters are chosen on each train window only, then scored untouched
on the following test window.  The headline number is the concatenated
out-of-sample result -- never the in-sample optimum, which is exactly
the number overfitting inflates.
"""
from __future__ import annotations
import itertools, statistics
from dataclasses import dataclass, field, replace
from typing import Any
from .config import StrategyConfig
from .engine import BacktestEngine
from .exceptions import ValidationError
from .metrics import compute_metrics
from .models import Candle

def parameter_grid(grid: dict[str, list[Any]]) -> list[dict[str, Any]]:
    if not grid or any(not v for v in grid.values()):
        raise ValidationError("grid must map each parameter to a non-empty list")
    keys = sorted(grid)
    return [dict(zip(keys, combo)) for combo in itertools.product(*(grid[k] for k in keys))]

def score_metrics(m: dict, *, min_trades: int = 3) -> float:
    """Expectancy scaled by trade count, penalised for drawdown/liquidation."""
    if m["total_trades"] < min_trades: return float("-inf")
    return (m["expectancy"] * (m["total_trades"] ** 0.5)
            - 0.5 * m["max_drawdown"] - 100.0 * m["liquidations"])

def _run(candles: list[Candle], cfg: StrategyConfig) -> dict:
    r = BacktestEngine(cfg).run(candles)
    return compute_metrics(r.trades, r.equity_curve, cfg.initial_capital)

@dataclass
class WalkForwardFold:
    fold: int; train_start: int; train_end: int; test_end: int
    best_params: dict[str, Any]; in_sample: dict; out_of_sample: dict
    candidates_evaluated: int
    def to_dict(self) -> dict: return {**self.__dict__}

@dataclass
class WalkForwardResult:
    folds: list[WalkForwardFold] = field(default_factory=list)
    @property
    def oos_total_pnl(self) -> float: return sum(f.out_of_sample["total_pnl"] for f in self.folds)
    @property
    def oos_trades(self) -> int: return sum(f.out_of_sample["total_trades"] for f in self.folds)
    @property
    def decay(self) -> float:
        """OOS expectancy / IS expectancy (<1 means the edge decays)."""
        iss = [f.in_sample["expectancy"] for f in self.folds if f.in_sample["total_trades"]]
        oos = [f.out_of_sample["expectancy"] for f in self.folds if f.out_of_sample["total_trades"]]
        if not iss or not oos or statistics.fmean(iss) == 0: return 0.0
        return statistics.fmean(oos) / statistics.fmean(iss)
    @property
    def param_stability(self) -> dict[str, float]:
        """Fraction of folds agreeing with the modal value, per parameter."""
        if not self.folds: return {}
        out = {}
        for k in self.folds[0].best_params:
            vals = [f.best_params[k] for f in self.folds]
            out[k] = max(vals.count(v) for v in set(vals)) / len(vals)
        return out
    def to_dict(self) -> dict:
        return {"folds": [f.to_dict() for f in self.folds], "oos_total_pnl": round(self.oos_total_pnl, 8),
                "oos_trades": self.oos_trades, "expectancy_decay": round(self.decay, 6),
                "param_stability": self.param_stability}

def walk_forward_optimize(candles: list[Candle], base: StrategyConfig,
                          grid: dict[str, list[Any]], *, train_size: int, test_size: int,
                          step: int | None = None, min_trades: int = 3) -> WalkForwardResult:
    if train_size < 10 or test_size < 1: raise ValidationError("train_size >= 10 and test_size >= 1 required")
    if len(candles) < train_size + test_size: raise ValidationError("not enough candles for one fold")
    combos = parameter_grid(grid); step = step or test_size
    if step < 1: raise ValidationError("step must be >= 1")
    result = WalkForwardResult(); start = 0; fold_no = 0
    while start + train_size + test_size <= len(candles):
        train = candles[start:start + train_size]
        test = candles[start + train_size:start + train_size + test_size]
        best: tuple[float, dict, dict] | None = None
        for params in combos:
            try: cfg = replace(base, **params)
            except Exception: continue
            m = _run(train, cfg); s = score_metrics(m, min_trades=min_trades)
            if best is None or s > best[0]: best = (s, params, m)
        assert best is not None
        _, params, is_m = best
        oos_m = _run(test, replace(base, **params))
        result.folds.append(WalkForwardFold(fold_no, start, start + train_size,
                                            start + train_size + test_size, params, is_m, oos_m, len(combos)))
        fold_no += 1; start += step
    return result
