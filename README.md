# smc-zone-backtester

[![CI](https://github.com/Clidyewarqwq/smc-zone-backtester/actions/workflows/ci.yml/badge.svg)](https://github.com/Clidyewarqwq/smc-zone-backtester/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)

A small, dependency-free Python backtester for a layered Smart Money
Concepts (SMC) zone strategy: fair value gaps (FVG) and order blocks
(OB) are detected as price zones, each zone hosts a single-use probe
order, and a touched zone is entered in evenly spaced layers with a
fixed lot size per layer.

> **This is a research tool, not financial advice.** The strategy it
> implements can lose the entire principal, and does so by design in
> strong trends (see [Risk & overfitting](#risk--overfitting)). Nothing
> here is a recommendation to trade.

## Features

- **Pure standard library**, Python >= 3.10 — no numpy/pandas, nothing to
  break. `src/` layout, typed dataclasses, custom exceptions.
- **FVG detection** — bullish `C.low > A.high` → zone `[A.high, C.low]`;
  bearish `C.high < A.low` → zone `[C.high, A.low]`; middle candle must
  pass a body-ratio filter.
- **Order blocks** — swing-pivot candle ranges at internal (±5) and
  swing (±50) scales; only the most recent 5 live zones per group stay
  armed, older untouched ones expire.
- **Single-use zones** — the first touch permanently invalidates a zone;
  a filled probe cancels every other live probe order. No look-ahead:
  zones only become live after their confirmation candle closes.
- **Layered entries** — a touched zone is split into N evenly spaced
  layers (default 5, hard cap 20), fixed lot size per layer.
- **Margin-based take-profit** — target profit = filled margin × ROI,
  where margin = lots × contract multiplier × average entry / leverage;
  recomputed after every layer fill.
- **Liquidation & wallet model** — liquidation when floating loss
  reaches equity; fixed principal, profit withdrawal at a configurable
  multiplier, and tracked principal replenishment after a wipe-out.
- **Realistic costs** — entry/exit fees, adverse slippage, and a
  per-candle funding / overnight-interest charge.
- **Honest metrics** — win rate, expectancy, profit factor, Sharpe
  ratio, max drawdown, plus breakdowns **by filled layers** and **by
  trend strength at entry**, so the fully-filled-in-a-trend loss bucket
  cannot hide behind a good headline win rate.
- **CLI + library API**, validated CSV loading, seeded synthetic data,
  strict JSON config validation, JSON/Markdown reports.

## Advanced features (0.2.0)

- **Multi-timeframe** (`timeframe`) — resampling, closed-bar-only HTF EMA
  bias (no look-ahead), weighted MTF confluence, zone filtering by bias.
- **Order-flow proxies & liquidity sweeps** (`orderflow`) — signed-volume
  delta, CVD, delta divergence, equal-high/low liquidity pools, sweep
  detection (wick beyond range + close back inside), absorption and
  displacement gauges. OHLCV proxies, not tick data.
- **Data validation** (`validation`) — quality score covering gaps,
  duplicates, out-of-order bars, zero-volume/flat/stale bars and robust
  return outliers; `strict=True` fails the run below a score of 80.
- **Walk-forward optimisation** (`optimization`) — grid search fitted on
  each train window only, judged untouched out-of-sample, with expectancy
  decay and parameter-stability reporting.
- **Monte Carlo** (`montecarlo`) — block-bootstrap of trade PnL: equity
  and drawdown percentiles, profit/ruin probabilities.
- **Plugin strategies** (`plugins`) — register any object with
  `name` + `generate(candles)`; built-ins: sweep reversal, momentum
  breakout, mean reversion.
- **HTML report** (`html_report`) — self-contained page with inline
  SVG equity/drawdown charts, metric cards and a trades table.

```python
from smc_zone_backtester import (generate_synthetic, validate_candles,
    mtf_confluence, detect_sweeps, run_plugins, bootstrap_trades)
candles = generate_synthetic(1200, seed=42)
print(validate_candles(candles).to_dict())
print(mtf_confluence(candles, [4, 12, 48])[-1].to_dict())
print(len(detect_sweeps(candles)), len(run_plugins(candles)))
```

Full tour: `docs/advanced.md` and `examples/advanced_demo.py`.


## Architecture & composite features (0.3.0)

Layered packages (dsh-Go style; dependencies point one way, facts travel
as typed events) -- full map in [`docs/architecture.md`](docs/architecture.md),
agent rules in [`AGENTS.md`](AGENTS.md):

```
reporting/  metrics + JSON/Markdown/HTML     runtime/  engine, portfolio, plugins
analysis/   indicators, order flow, MTF      core/     models, config, EventBus
```

- **Event stream** (`core.events`) — immutable `Event(kind, index, payload,
  symbol, available_at)`; `available_at > index` *is* look-ahead and
  `check_stream()` audits it. `EventBus` pub/sub with failure isolation and
  JSONL replay; builders for bars/zones/sweeps/signals/results.
- **Order-flow profile** — `footprint_proxy`, `orderflow_profile` (POC +
  70% value area), `cvd_slope`, and `enriched_sweeps`: liquidity sweeps
  scored by wick, volume, equal-high/low pool proximity, delta confirmation
  and closed-bar MTF agreement. OHLCV proxies, labelled as such.
- **Multi-timeframe, provably no look-ahead** — `htf_available_at`,
  `closed_htf_bars_available`, and `audit_no_lookahead()`: a metamorphic
  audit where truncating the future must not change the past.
- **Portfolio backtest** — `run_portfolio({symbol: candles}, weights=...)`:
  independent capital sleeves (no shared margin to hide a liquidation),
  bar-aligned aggregate equity, contribution, correlation matrix,
  diversification ratio, merged symbol-tagged event stream.
- **Plugins, loadable** — `load_plugin("module:attr")`, `validate_plugin`,
  `plugin_manifests` on top of the 0.2 registry.

```python
from smc_zone_backtester import (EventBus, audit_no_lookahead,
    enriched_sweeps, generate_synthetic, orderflow_profile, run_portfolio)
aaa, bbb = generate_synthetic(600, seed=1), generate_synthetic(500, seed=2)
print(orderflow_profile(aaa)["poc_price"], len(enriched_sweeps(aaa, mtf_factors=[4, 12])))
print(audit_no_lookahead(aaa, [4, 12])["ok"])
bus = EventBus()
pf = run_portfolio({"AAA": aaa, "BBB": bbb}, weights={"AAA": 3, "BBB": 1}, bus=bus)
print(pf.to_dict()["net_profit"], len(bus), bus.counts())
```

Tour: `examples/composite_demo.py`. Pre-0.3 flat imports keep working.

## Install

```bash
git clone https://github.com/Clidyewarqwq/smc-zone-backtester.git
cd smc-zone-backtester
pip install -e .
```

No installation is required to run the tests or the example — they add
`src/` to the path themselves (see below).

## Quickstart

Run a backtest on seeded synthetic data and write a JSON report:

```bash
smc-backtest backtest --synthetic 500 --seed 42 \
    --config examples/config.json --out report.json
```

Without installing, the same thing via the module entry point:

```bash
PYTHONPATH=src python -m smc_zone_backtester backtest \
    --synthetic 500 --seed 42 --out report.md
```

Backtest your own OHLCV CSV (`timestamp,open,high,low,close[,volume]`):

```bash
smc-backtest backtest --csv data.csv --config examples/config.json --out report.md
```

List detected zones without trading:

```bash
smc-backtest zones --csv data.csv
smc-backtest zones --synthetic 500 --seed 42
```

Run the bundled example and the test suite:

```bash
python examples/run_synthetic.py
python -m unittest discover -v
```

Library use:

```python
from smc_zone_backtester import (
    BacktestEngine, StrategyConfig, compute_metrics, load_csv,
)

config = StrategyConfig.from_json_file("examples/config.json")
candles = load_csv("data.csv")
result = BacktestEngine(config).run(candles)
metrics = compute_metrics(result.trades, result.equity_curve,
                          config.initial_capital)
print(metrics["win_rate"], metrics["expectancy"], result.wallet.net_profit)
```

## Configuration

All parameters live in one JSON object (see `examples/config.json`).
Unknown keys and out-of-range values are rejected with an error — a typo
must never silently fall back to a default.

| Key | Default | Meaning |
|---|---|---|
| `initial_capital` | `10000.0` | Fixed wallet principal |
| `leverage` | `10.0` | Leverage used in the margin formula |
| `contract_multiplier` | `1.0` | Units per lot |
| `lot_per_layer` | `0.1` | Fixed lot size of every layer |
| `layers` | `5` | Layers per touched zone |
| `max_layers` | `20` | Hard cap on layers (max 20) |
| `take_profit_roi` | `0.5` | TP target = filled margin × this ROI |
| `fee_rate` | `0.0005` | Fee fraction of notional, entry and exit |
| `slippage_bps` | `1.0` | Adverse slippage per fill, in basis points |
| `funding_rate_per_candle` | `0.0` | Funding / overnight interest per candle held |
| `fvg_min_body_ratio` | `0.3` | Min. middle-candle body ÷ range for an FVG |
| `ob_internal_window` | `5` | Internal pivot window (± bars) |
| `ob_swing_window` | `50` | Swing pivot window (± bars) |
| `ob_keep` | `5` | Most-recent live OB zones kept armed per group |
| `withdrawal_multiplier` | `2.0` | Withdraw excess above principal at this balance multiple |
| `trend_lookback` | `20` | Bars used to measure trend strength at entry |
| `enable_fvg` | `true` | Detect FVG zones |
| `enable_ob` | `true` | Detect order-block zones |

## Strategy summary

1. Detect FVG and OB zones. Every live zone carries a probe order.
2. The first zone price touches fills its first layer, is permanently
   invalidated, and cancels all other probe orders. Zones confirmed
   while a position is open are discarded — positions never stack.
3. The remaining layers of the touched zone fill as price trades deeper
   into it, each at a fixed lot size, improving the average entry.
4. Take-profit sits where gross profit equals filled margin × ROI.
   There is **no stop-loss** other than liquidation (floating loss
   reaching equity).
5. After each close, the wallet either withdraws profit above the fixed
   principal (once the balance reaches the withdrawal multiplier) or,
   after a liquidation, is replenished back to principal — with the
   replenishment tracked so net-profit accounting stays honest.

Full specification, including intrabar ordering assumptions:
[`docs/strategy.md`](docs/strategy.md).

## Risk & overfitting

Read [`docs/overfitting.md`](docs/overfitting.md) before believing any
result from this tool. In short:

- **Fully-filled positions are the loss engine.** Averaging into a zone
  wins often and small; when price keeps going, every layer fills and
  the position is at maximum size exactly when it is most wrong.
- **Strong trends break it.** A zone touched mid-trend is frequently
  just a pause before continuation, not a reversal.
- **No stop-loss** means the tail outcome is liquidation of the whole
  principal; the wallet model makes that cost explicit instead of
  hiding it in a smooth equity curve.
- **Parameter tuning on one sample is overfitting.** Layer count, ROI,
  body-ratio threshold, and pivot windows can all be tuned until a
  backtest looks great and means nothing. Use out-of-sample data,
  walk-forward checks, and the by-layer / by-trend breakdowns.

Past backtest performance — especially on synthetic data — does not
predict future results.

## Roadmap

- [ ] Walk-forward / out-of-sample evaluation harness
- [ ] Optional stop-loss and max-layers-by-volatility rules (off by default)
- [ ] Multi-timeframe zone detection (higher-timeframe zones, lower-timeframe entries)
- [ ] Tick / lower-timeframe intrabar resolution instead of conservative ordering
- [ ] HTML report with equity curve and per-trade layer visualisation
- [ ] Parameter-sensitivity heatmaps to expose overfit regions

## Contributing

Issues and pull requests are welcome. Please keep the zero-dependency
rule, add a `unittest` case for every behaviour change, and make sure
`python -m unittest discover` passes on Python 3.10+.

## License

[MIT](LICENSE)

## Support

If this project saved you time, a tip is appreciated — USDT (TRC20):

```
TTdkQmdTAsDrD5cFfNEP3iV3W8T7P7sphG
```

Please double-check the network (TRC20) and address before sending;
crypto transfers are irreversible.
