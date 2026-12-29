"""Monte Carlo resampling of trade PnL: sequence risk and ruin odds.

A backtest is one ordering of its trades.  Block bootstrap preserves
short-range dependence (losing streaks cluster) while showing how much
of the final equity was luck of ordering.
"""
from __future__ import annotations
import random, statistics
from dataclasses import dataclass
from .exceptions import ValidationError

def _pct(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals: return 0.0
    i = min(len(sorted_vals) - 1, max(0, round(q * (len(sorted_vals) - 1))))
    return sorted_vals[i]

@dataclass(frozen=True)
class MonteCarloResult:
    n_simulations: int; n_trades: int; initial_capital: float
    final_equity_p5: float; final_equity_p50: float; final_equity_p95: float
    max_drawdown_p50: float; max_drawdown_p95: float
    prob_profit: float; prob_ruin: float; expected_final_equity: float
    def to_dict(self) -> dict: return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in self.__dict__.items()}

def bootstrap_trades(pnls: list[float], *, initial_capital: float = 10_000.0,
                     n_simulations: int = 1000, block_size: int = 1, seed: int = 42,
                     ruin_fraction: float = 0.5) -> MonteCarloResult:
    """Resample trade PnLs (moving blocks) and replay equity paths."""
    if not pnls: raise ValidationError("pnls must not be empty")
    if n_simulations < 1 or block_size < 1: raise ValidationError("n_simulations/block_size must be >= 1")
    if initial_capital <= 0 or not 0 < ruin_fraction <= 1:
        raise ValidationError("initial_capital > 0 and ruin_fraction in (0, 1] required")
    rng = random.Random(seed); n = len(pnls); finals, dds = [], []
    ruin_level = initial_capital * (1 - ruin_fraction); ruined = profitable = 0
    for _ in range(n_simulations):
        seq: list[float] = []
        while len(seq) < n:
            s = rng.randrange(n)
            seq.extend(pnls[(s + j) % n] for j in range(block_size))
        equity = peak = initial_capital; max_dd = 0.0; hit_ruin = False
        for p in seq[:n]:
            equity += p; peak = max(peak, equity); max_dd = max(max_dd, peak - equity)
            if equity <= ruin_level: hit_ruin = True
        finals.append(equity); dds.append(max_dd)
        ruined += hit_ruin; profitable += equity > initial_capital
    finals.sort(); dds.sort()
    return MonteCarloResult(n_simulations, n, initial_capital, _pct(finals, .05), _pct(finals, .5),
                            _pct(finals, .95), _pct(dds, .5), _pct(dds, .95),
                            profitable / n_simulations, ruined / n_simulations,
                            statistics.fmean(finals))

def shuffle_equity(pnls: list[float], *, initial_capital: float = 10_000.0, seed: int = 42) -> list[float]:
    """One shuffled equity path (same trades, different order)."""
    seq = list(pnls); random.Random(seed).shuffle(seq)
    out, eq = [initial_capital], initial_capital
    for p in seq: eq += p; out.append(eq)
    return out
