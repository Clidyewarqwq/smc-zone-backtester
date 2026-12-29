# Advanced features (0.2.0)

| Module | What it does | Key caveat |
|---|---|---|
| `timeframe` | Resample to HTF bars, EMA bias per base bar, weighted MTF confluence, zone filtering | Bias uses **closed** HTF bars only; first block is neutral |
| `orderflow` | Signed-volume delta proxy, CVD, delta divergence, swing points, equal-high/low liquidity pools, liquidity-sweep detection, absorption/displacement | OHLCV proxy, **not** tick/footprint order flow |
| `validation` | Data-quality score: gaps, duplicates, out-of-order, zero-volume, flat bars, stale runs, robust return outliers | Score < 80 with `strict=True` raises `DataError` |
| `optimization` | Walk-forward grid optimisation: fit on train, judge untouched on test; expectancy decay + parameter stability | Headline = OOS only; in-sample optimum is selection bias |
| `montecarlo` | Block-bootstrap of trade PnL: equity percentiles, drawdown distribution, ruin/profit probability | Resampling cannot invent regimes absent from the trades |
| `plugins` | `StrategyPlugin` protocol + registry; built-ins: sweep reversal, momentum breakout, mean reversion | Signals are candidates, not orders; no position sizing |
| `html_report` | Self-contained HTML (inline CSS/SVG equity + drawdown, metric cards, trades table) | Escapes all interpolated text; no external assets |

See `examples/advanced_demo.py` for an end-to-end run combining all of the above.
