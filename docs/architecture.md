# Architecture (0.3.0)

Layered packages in the style of small Go services (dsh-Go): each layer
has one job, dependencies point one way, and facts travel as typed
events instead of shared mutable state.

```
reporting/   metrics, JSON/Markdown/HTML          (read-only)
runtime/     engine, portfolio, plugins, optimise, Monte Carlo
analysis/    indicators, order flow, MTF, validation (pure functions)
core/        models, config, exceptions, Event/EventBus
             ^ dependencies only ever point down this list
```

Flat modules (`engine.py`, `orderflow.py`, ...) remain the canonical
implementations and the pre-0.3 import paths; the layered packages are
the supported facades for new code:

```python
from smc_zone_backtester.core import Event, EventBus, Candle
from smc_zone_backtester.analysis import enriched_sweeps, orderflow_profile
from smc_zone_backtester.runtime import BacktestEngine, run_portfolio
from smc_zone_backtester.reporting import compute_metrics, render_html_report
```

## Event stream

`core.events.Event(kind, index, payload, symbol, available_at)` is
immutable. `available_at` is the first bar at which the fact could
legally be known; `available_at > index` is look-ahead by definition
and `check_stream(events)` / `assert_no_lookahead(events)` audit it
mechanically. `EventBus` is synchronous pub/sub (`subscribe(kind, fn)`,
`"*"` for all) with an ordered, JSONL-replayable history; a failing
handler is isolated and recorded in `bus.errors` (`strict=True`
re-raises) so a broken plugin cannot corrupt a run.

Kinds: `bar`, `zone_created` (decision index = confirmation + 1),
`zone_touched`, `sweep`, `signal`, `trade_opened`, `trade_closed`,
`equity`, `portfolio`, `custom`. Builders: `events_from_candles/zones/
sweeps/signals/result`.

## No-look-ahead invariants

1. Zones become live only after their confirmation candle closes.
2. HTF bias for base bars in block *k* uses HTF bars `0..k-1` only
   (`analysis.timeframe.htf_bias`, `closed_htf_bars_available`,
   `htf_available_at`).
3. `audit_no_lookahead(candles, factors)` is a metamorphic proof:
   truncating the future must not change any past confluence value.
4. Sweep enrichment annotates with that same closed-bar bias, never
   the forming HTF candle.

## Order flow & liquidity sweeps (proxies, labelled as such)

OHLCV cannot measure aggressor flow. `footprint_proxy` splits volume
buy/sell by close location; `orderflow_profile` aggregates it by price
(POC + 70% value area); `cvd_slope` normalises delta drift by volume;
`enriched_sweeps` scores each sweep by wick, volume ratio, equal-high/
low pool proximity, delta confirmation and MTF agreement
(`sweep_quality`). Treat scores as ranking heuristics, not evidence.

## Portfolio backtest

`runtime.run_portfolio({symbol: candles}, weights=..., configs=...)`
runs one independent sleeve per symbol on its capital slice. Sleeves
never share margin; aggregate equity is the bar-aligned sum (shorter
series padded flat). Output includes per-sleeve wallets, contribution,
equity-return correlation matrix, max drawdown, diversification ratio
and the merged, symbol-tagged event stream (optionally published to a
caller-supplied `EventBus`).

## Plugins

Contract: `name: str` + `generate(candles) -> list[Signal]`.
`register_plugin`, `run_plugins`, `validate_plugin`,
`plugin_manifests`, and `load_plugin("module:attr")` for dynamic
loading (instance, class or factory). Loading code is executing code:
only load specs you trust.
