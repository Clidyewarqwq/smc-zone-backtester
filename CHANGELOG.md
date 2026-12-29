# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-29

### Added

- Layered packages `core`/`analysis`/`runtime`/`reporting` + `docs/architecture.md` + `AGENTS.md`.
- `core.events`: typed event stream, `EventBus` pub/sub, JSONL replay, look-ahead audit.
- Order flow: footprint proxy, volume profile (POC/value area), CVD slope, enriched liquidity sweeps.
- MTF guards: `htf_available_at`, metamorphic `audit_no_lookahead`.
- `runtime.portfolio`: multi-symbol portfolio backtest with sleeves, correlation, contributions.
- Plugin loader/manifests; `examples/composite_demo.py`; expanded test suite (88 total).


## [0.2.0] - 2026-12-29

### Added

- `timeframe`: multi-timeframe resampling, closed-bar HTF bias, MTF confluence, zone filtering.
- `orderflow`: delta/CVD proxies, liquidity pools, liquidity-sweep detection, absorption/displacement.
- `validation`: data-quality scoring (gaps, duplicates, outliers, stale/zero-volume bars).
- `optimization`: walk-forward grid optimisation with OOS decay and parameter stability.
- `montecarlo`: block-bootstrap trade resampling, ruin/profit probabilities.
- `plugins`: strategy plugin registry (sweep reversal, momentum breakout, mean reversion).
- `html_report`: self-contained HTML report with inline SVG charts.
- `docs/advanced.md`, `examples/advanced_demo.py`, 20 new tests (65 total).


## [0.1.0] - 2026-12-29

### Added

- FVG detection (bullish/bearish three-candle gaps) with a middle-candle
  body-ratio filter.
- Order-block detection from swing pivots at internal (±5) and swing
  (±50) scales, keeping only the most recent 5 live zones per group
  armed (older untouched zones expire).
- Single-use zones: first touch permanently invalidates a zone; a filled
  probe order cancels all other live probe orders.
- Layered entries: each touched zone is split into N evenly spaced
  layers (default 5, hard cap 20) with a fixed lot size per layer.
- Take-profit at filled margin × ROI; liquidation when floating loss
  reaches equity.
- Fixed-principal wallet model with profit withdrawal at a configurable
  multiplier and principal replenishment after liquidation.
- Fees, adverse slippage, and per-candle funding / overnight interest.
- Metrics: win rate, expectancy, profit factor, Sharpe ratio, max
  drawdown, plus breakdowns by filled layers and trend strength.
- Validated CSV loading, seeded synthetic data generation, JSON config
  with strict validation, and a `backtest` / `zones` CLI producing JSON
  or Markdown reports.
