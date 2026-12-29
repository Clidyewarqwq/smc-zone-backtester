# AGENTS.md

Guidance for coding agents working in this repository.

## Commands

```bash
PYTHONPATH=src python3 -m unittest discover -s tests   # full suite
PYTHONPATH=src python3 examples/composite_demo.py      # 0.3 tour
python3 -m pip install -e .                            # optional
```

## Layout & dependency rules

- Layers: `core` < `analysis` < `runtime` < `reporting`
  (see `docs/architecture.md`). Never import upward.
- Flat modules are canonical implementations; layered packages are
  facades. New public API must be exported from both the layer package
  and `smc_zone_backtester/__init__.py`, with tests.
- Pure standard library, Python >= 3.10. No numpy/pandas, ever.

## Non-negotiables

- **No look-ahead.** Anything derived from bar *i* may only affect
  decisions at bars > *i* (zones: confirmation close + 1; HTF: closed
  bars only). New analysis code ships with a truncation/metamorphic
  test or an `available_at` event audit.
- **Honest labelling.** OHLCV order flow is a proxy; synthetic data is
  a smoke test, not validation; a good backtest is not an edge. Keep
  risk/overfitting wording in README and reports.
- Deterministic: every stochastic routine takes an explicit seed.
- Costs (fees, slippage, funding, liquidation) stay in the engine;
  do not add a "gross PnL" shortcut path.
- Tests first for engine/portfolio changes; run the whole suite and
  report the count. Do not weaken a failing assertion to go green.
