# Risk & overfitting

This strategy family has a seductive backtest profile and a dangerous
tail. This page explains why, and how to use this tool without fooling
yourself.

## The structural problem: averaging into being wrong

Layered zone entries are a form of averaging down (for longs) into a
price area that was *supposed* to reverse. The payoff shape is:

- **Most trades:** price touches the zone edge, one or two layers fill,
  price reverts, take-profit hits. Small, frequent wins. High win rate.
- **The trades that matter:** price slices through the whole zone.
  Every layer fills, so the position reaches maximum size at exactly
  the moment the zone thesis is proven wrong. With no stop-loss, the
  exit is liquidation — the entire principal.

That is why the report always breaks PnL down **by filled layers**: if
the fully-filled bucket loses more than all other buckets win, the
strategy is a martingale in a nicer outfit, whatever the headline win
rate says. A 90% win rate with one liquidation per twenty trades is a
losing system at these payoff ratios; expectancy and net profit
(including replenishments) are the numbers that count.

## Strong trends run over zones

Zones are reversal bets. In a strong trend, an FVG or order block in
the trend's path is often just where price paused before continuing —
the first touch fills the probe, continuation fills the rest. The
**by-trend-strength** breakdown exists to measure this directly. If
the strong-trend bucket is deeply negative, consider that a structural
feature of the strategy, not a parameter problem to tune away.

## Overfitting traps specific to this strategy

Every knob below can be tuned until a single historical sample looks
excellent:

- `layers` / `lot_per_layer` — sizing the tail away *on this sample*.
- `take_profit_roi` — picking the exit that this sample happened to reach.
- `fvg_min_body_ratio`, `ob_internal_window`, `ob_swing_window`,
  `ob_keep` — selecting which zones "would have worked".
- `withdrawal_multiplier` — cosmetic; it changes cash-flow timing, not
  edge. Never tune it to improve a result.
- The sample itself: one symbol, one timeframe, one market regime.
  Zones behave differently in ranges vs. trends, and a sample dominated
  by ranging markets will flatter this strategy enormously.

Synthetic data (`--synthetic`) is a random walk. It exists for smoke
tests and demos. Any "performance" on it is meaningless by
construction.

## How to evaluate honestly

1. **Split the data.** Tune on one period, evaluate once on a later,
   untouched period. If you peek and re-tune, it is no longer
   out-of-sample.
2. **Walk forward.** Repeatedly tune on a rolling window and test on
   the next window; report the stitched out-of-sample result.
3. **Vary parameters.** A real edge degrades gracefully when a
   parameter moves ±20%. A cliff means you fitted noise.
4. **Change symbol and timeframe.** An edge that exists on exactly one
   chart is usually an artefact of that chart.
5. **Stress the costs.** Double fees and slippage, add funding. Edges
   that survive only at zero cost are not edges.
6. **Count liquidations, not just PnL.** Report how many times the
   principal was wiped out and replenished. Decide in advance how many
   wipe-outs you can actually tolerate — financially and psychologically.
7. **Pre-commit.** Write down parameters and acceptance criteria before
   running the out-of-sample test.

## Modelling limitations

- OHLC bars hide intrabar paths; the engine uses conservative ordering
  (liquidation before take-profit within a bar), but real fills can
  still differ, especially around gaps and news.
- Liquidation is modelled as an exact fill at the computed price; real
  venues add maintenance-margin rules, partial liquidations, funding
  spikes, and slippage that this model does not capture.
- No partial fills, no order-book depth, no exchange outages, no
  latency. Live results will be worse than backtest results; the only
  question is by how much.

## Bottom line

Treat every result from this tool as a hypothesis, not evidence. The
strategy can and eventually will fully fill into a continuing trend;
size and expectations must be set so that day is survivable, because
no parameter set removes it.
