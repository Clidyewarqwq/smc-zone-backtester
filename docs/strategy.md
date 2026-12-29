# Strategy specification

This document is the precise, implementation-level definition of the
strategy that `smc-zone-backtester` simulates. If the code and this
document ever disagree, the code (and its tests) wins — please file an
issue.

## Zones

### Fair value gaps (FVG)

For three consecutive candles A, B, C:

| Type | Condition | Zone | Direction |
|---|---|---|---|
| Bullish FVG | `C.low > A.high` | `[A.high, C.low]` | long |
| Bearish FVG | `C.high < A.low` | `[C.high, A.low]` | short |

The middle candle B must pass a body filter:
`|B.close − B.open| / (B.high − B.low) ≥ fvg_min_body_ratio`
(default 0.3). Weak-bodied middle candles produce gaps that are mostly
noise, so they are discarded.

### Order blocks (OB)

An order block is the full `[low, high]` range of a swing-pivot candle:

- swing-low pivot → bullish OB, direction long;
- swing-high pivot → bearish OB, direction short.

Pivots are strict: a swing high's high must exceed the highs of the
`window` bars on both sides (mirror for lows). Two scales are tracked —
internal (`±ob_internal_window`, default 5) and swing
(`±ob_swing_window`, default 50). Only the most recent `ob_keep`
(default 5) **live** zones of each of the four groups (internal
high/low, swing high/low) stay armed: as a newer zone in a group is
confirmed, the oldest untouched one expires. Retention is enforced as
zones go live, never with hindsight over the whole sample. A pivot
found at both scales is de-duplicated.

### No look-ahead

A zone becomes live only after its confirmation candle closes: candle C
for an FVG, `pivot + window` for an OB. The earliest possible fill is
the following candle.

## Order lifecycle

The engine is a two-state machine: `IDLE → IN_POSITION → IDLE`.

1. **Probe orders.** While idle, every live zone carries a probe order
   at its nearest edge.
2. **First touch.** The first zone whose range intersects a candle's
   range fills its first layer. That zone is permanently invalidated
   (single-use — it can never be traded again, even after the position
   closes), and **all other live probe orders are cancelled**.
3. **Layering.** The touched zone is split into
   `N = min(layers, max_layers)` evenly spaced layer prices (default
   N = 5, hard cap 20), nearest edge first, each layer a fixed
   `lot_per_layer`. Deeper layers fill as price trades through them,
   including several layers inside one candle.
4. **No stacking.** Zones confirmed while a position is open are
   discarded. A new position can only start from a zone confirmed after
   the previous position closed.

## Exits

### Take-profit

```
margin      = filled_lots × contract_multiplier × average_entry / leverage
target      = margin × take_profit_roi
tp_price    = average_entry ± target / (filled_lots × contract_multiplier)
```

(`+` for long, `−` for short.) The TP price is recomputed after every
layer fill, so averaging in moves the target closer in price terms
while increasing the absolute target.

### Liquidation

There is no stop-loss. If the floating loss at a candle's worst price
(long: low; short: high) reaches the account equity
(`balance − entry fees − accrued funding`), the position is closed at
the computed liquidation price and the principal is gone.

### End of data

A position still open after the last candle is closed at the last
close, marked `end_of_data`.

### Intrabar ordering (conservative)

OHLC bars do not reveal the path price took inside the bar. The engine
assumes the worst plausible ordering per candle:

1. layer fills reachable within the bar,
2. liquidation check at the worst price,
3. take-profit check at the best price.

If both liquidation and TP are reachable in one bar, liquidation wins.
This biases results pessimistically rather than flattering them.

## Costs

- **Fees:** `fee_rate × notional` on every layer fill and on exit.
- **Slippage:** `slippage_bps` applied adversely to every fill price.
- **Funding / overnight interest:** `funding_rate_per_candle × filled
  notional` for every candle held after the entry candle.

## Wallet model

The wallet has a **fixed principal** (`initial_capital`):

- When the balance reaches `principal × withdrawal_multiplier`, the
  excess above principal is withdrawn and the balance resets to
  principal.
- After a liquidation, the wallet is replenished back to principal.
  Replenishments are tracked separately, so

  ```
  net_profit = total_withdrawn + balance − principal − total_replenished
  ```

  always reflects the true cash outcome, including every wipe-out.
  A strategy that liquidates repeatedly cannot look profitable by
  quietly refilling the account.

## Metrics and breakdowns

Headline metrics: win rate, expectancy (mean PnL per trade), profit
factor, per-trade Sharpe ratio (annualised), and maximum drawdown of
the equity curve (net profit + principal, marked to market while in a
position).

Two breakdowns are always reported because they expose this strategy's
known failure mode:

- **By filled layers** — PnL grouped by how many layers filled. Expect
  the fully-filled bucket to dominate losses.
- **By trend strength at entry** — absolute fractional move over
  `trend_lookback` bars, bucketed weak (< 1%), medium (< 3%), strong
  (≥ 3%). Expect the strong-trend bucket to be where zones get run over.
