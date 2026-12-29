"""Backtest engine: a deterministic state machine over OHLC candles.

State machine
-------------
``IDLE`` --(a live zone is touched; probe layer fills)--> ``IN_POSITION``
``IN_POSITION`` --(take-profit / liquidation / end of data)--> ``IDLE``

Rules implemented:

* Order-block retention: only the most recent ``ob_keep`` live zones of
  each OB group (internal/swing x bull/bear) stay armed; older untouched
  ones expire as newer ones are confirmed.
* Every live zone carries a probe order. The first zone touched fills its
  first layer, is permanently invalidated (single-use), and all other
  live probe orders are cancelled. Zones confirmed while a position is
  open are discarded, so positions never stack.
* The touched zone is split into ``N`` evenly spaced layers
  (``N = min(layers, max_layers)``, default 5, hard cap 20), each with a
  fixed lot size. Deeper layers fill as price trades through them.
* Take-profit: target profit = filled margin x ROI, where
  margin = lots x contract multiplier x average entry / leverage.
  The TP price is recomputed after every layer fill.
* Liquidation: when the floating loss at the candle's worst price
  reaches the account equity, the position is closed at the computed
  liquidation price.
* Wallet: principal is fixed. When the balance reaches
  ``principal x withdrawal_multiplier`` the excess above principal is
  withdrawn and the balance resets to principal. After a liquidation
  the wallet is replenished back to principal (tracked separately, so
  net profit accounting stays honest).
* Costs: per-fill entry fee, exit fee, adverse slippage on every fill,
  and a per-candle funding / overnight-interest charge while open.

Intrabar ordering is conservative: layer fills first, then liquidation
(at the worst price), then take-profit (at the best price). If both
liquidation and TP are reachable inside one candle, liquidation wins.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .config import StrategyConfig
from .indicators import detect_zones, trend_strength
from .models import Candle, Trade, Zone

logger = logging.getLogger(__name__)


def compute_layers(config: StrategyConfig) -> int:
    """Number of layers per zone: requested value clamped to the cap."""
    return config.effective_layers


def layer_prices(zone: Zone, layers: int) -> list[float]:
    """Evenly spaced layer prices, nearest edge first.

    Long zones are entered from the top edge downwards; short zones from
    the bottom edge upwards.
    """
    if layers == 1:
        return [zone.mid]
    step = zone.width / (layers - 1)
    if zone.direction == "long":
        return [zone.high - i * step for i in range(layers)]
    return [zone.low + i * step for i in range(layers)]


def margin_required(lots: float, multiplier: float, avg_price: float, leverage: float) -> float:
    """Margin = lots x contract multiplier x average price / leverage."""
    return lots * multiplier * avg_price / leverage


def take_profit_price(
    direction: str, avg_entry: float, lots: float, multiplier: float,
    leverage: float, roi: float,
) -> float:
    """Price at which gross profit equals filled margin x ROI."""
    margin = margin_required(lots, multiplier, avg_entry, leverage)
    target = margin * roi
    qty = lots * multiplier
    offset = target / qty if qty else 0.0
    return avg_entry + offset if direction == "long" else avg_entry - offset


def is_liquidated(unrealized_pnl: float, equity: float) -> bool:
    """Liquidation triggers when floating loss reaches equity."""
    return unrealized_pnl < 0 and abs(unrealized_pnl) >= equity


@dataclass
class Wallet:
    """Fixed-principal wallet with withdrawals and replenishment."""

    principal: float
    withdrawal_multiplier: float = 2.0
    balance: float = field(init=False)
    total_withdrawn: float = 0.0
    total_replenished: float = 0.0
    withdrawals: int = 0
    liquidations: int = 0

    def __post_init__(self) -> None:
        self.balance = self.principal

    @property
    def net_profit(self) -> float:
        """Withdrawn + balance - principal - replenished."""
        return self.total_withdrawn + self.balance - self.principal - self.total_replenished

    def apply_pnl(self, pnl: float) -> None:
        self.balance += pnl

    def maybe_withdraw(self) -> float:
        """Withdraw the excess above principal once the trigger is hit."""
        if self.balance >= self.principal * self.withdrawal_multiplier:
            amount = self.balance - self.principal
            self.balance = self.principal
            self.total_withdrawn += amount
            self.withdrawals += 1
            logger.info("withdrew %.2f; balance reset to principal", amount)
            return amount
        return 0.0

    def replenish_after_liquidation(self) -> float:
        """Top the wallet back up to principal after a wipe-out."""
        amount = self.principal - self.balance
        if amount > 0:
            self.total_replenished += amount
            self.balance = self.principal
        self.liquidations += 1
        logger.info("liquidation: replenished %.2f to restore principal", amount)
        return max(amount, 0.0)

    def to_dict(self) -> dict:
        return {
            "principal": self.principal,
            "balance": round(self.balance, 8),
            "total_withdrawn": round(self.total_withdrawn, 8),
            "total_replenished": round(self.total_replenished, 8),
            "withdrawals": self.withdrawals,
            "liquidations": self.liquidations,
            "net_profit": round(self.net_profit, 8),
        }


@dataclass
class _Position:
    zone: Zone
    entry_index: int
    prices: list[float]  # all layer prices, nearest first
    filled: list[float] = field(default_factory=list)  # executed fill prices
    entry_fees: float = 0.0
    funding: float = 0.0
    trend: float = 0.0

    @property
    def direction(self) -> str:
        return self.zone.direction

    @property
    def avg_entry(self) -> float:
        return sum(self.filled) / len(self.filled)


@dataclass
class BacktestResult:
    trades: list[Trade]
    wallet: Wallet
    equity_curve: list[float]
    zones_total: int
    zones_touched: int

    def to_dict(self) -> dict:
        return {
            "wallet": self.wallet.to_dict(),
            "zones_total": self.zones_total,
            "zones_touched": self.zones_touched,
            "trades": [t.to_dict() for t in self.trades],
            "equity_curve": [round(e, 8) for e in self.equity_curve],
        }


class BacktestEngine:
    """Runs the layered-zone strategy over a candle series."""

    def __init__(self, config: StrategyConfig | None = None) -> None:
        self.config = config or StrategyConfig()

    # -- cost helpers -----------------------------------------------------
    def _slip(self, price: float, adverse_sign: int) -> float:
        """Apply adverse slippage; sign +1 raises price, -1 lowers it."""
        return price * (1 + adverse_sign * self.config.slippage_bps / 10_000.0)

    def _entry_fill_price(self, direction: str, price: float) -> float:
        return self._slip(price, +1 if direction == "long" else -1)

    def _exit_fill_price(self, direction: str, price: float) -> float:
        return self._slip(price, -1 if direction == "long" else +1)

    # -- main loop ---------------------------------------------------------
    def run(self, candles: list[Candle], zones: list[Zone] | None = None) -> BacktestResult:
        cfg = self.config
        if zones is None:
            zones = detect_zones(
                candles,
                enable_fvg=cfg.enable_fvg,
                enable_ob=cfg.enable_ob,
                fvg_min_body_ratio=cfg.fvg_min_body_ratio,
                ob_internal_window=cfg.ob_internal_window,
                ob_swing_window=cfg.ob_swing_window,
            )
        else:
            zones = sorted(zones, key=lambda z: (z.created_index, z.id))

        wallet = Wallet(cfg.initial_capital, cfg.withdrawal_multiplier)
        trades: list[Trade] = []
        equity_curve: list[float] = []
        live: list[Zone] = []
        pending = list(zones)
        position: _Position | None = None
        zones_touched = 0
        n_layers = compute_layers(cfg)

        for i, candle in enumerate(candles):
            # Zones confirmed at an earlier close become live now.
            still_pending = []
            for zone in pending:
                if zone.created_index < i:
                    if position is None:
                        live.append(zone)
                        self._enforce_ob_retention(live)
                    else:
                        zone.invalidated = True  # discarded while in a position
                else:
                    still_pending.append(zone)
            pending = still_pending

            if position is None and live:
                touched = [z for z in live if z.is_touched_by(candle)]
                if touched:
                    touched.sort(key=lambda z: (z.created_index, z.id))
                    zone = touched[0]
                    zone.consume()
                    zones_touched += 1
                    for other in live:
                        if other is not zone:
                            other.invalidated = True  # cancel other probe orders
                    live = []
                    position = _Position(
                        zone=zone,
                        entry_index=i,
                        prices=layer_prices(zone, n_layers),
                        trend=trend_strength(candles, i, cfg.trend_lookback),
                    )
                    logger.debug("probe filled zone %s at candle %d", zone.id, i)

            if position is not None:
                closed = self._advance_position(position, candle, i, wallet, trades)
                if closed:
                    position = None

            equity = wallet.net_profit + cfg.initial_capital
            if position is not None:
                equity += self._unrealized(position, candle.close) - position.entry_fees - position.funding
            equity_curve.append(equity)

        if position is not None and candles:
            self._close(position, len(candles) - 1, candles[-1].close,
                        "end_of_data", wallet, trades)
            equity_curve.append(wallet.net_profit + cfg.initial_capital)

        logger.info("backtest done: %d trades, net profit %.2f",
                    len(trades), wallet.net_profit)
        return BacktestResult(
            trades=trades,
            wallet=wallet,
            equity_curve=equity_curve,
            zones_total=len(zones),
            zones_touched=zones_touched,
        )

    def _enforce_ob_retention(self, live: list[Zone]) -> None:
        """Expire oldest untouched OB zones beyond ``ob_keep`` per group."""
        groups: dict[str, list[Zone]] = {}
        for zone in live:
            if zone.group.startswith("ob_"):
                groups.setdefault(zone.group, []).append(zone)
        for group_zones in groups.values():
            excess = len(group_zones) - self.config.ob_keep
            if excess > 0:
                for zone in group_zones[:excess]:  # live is in arrival order
                    zone.invalidated = True
                    live.remove(zone)
                    logger.debug("OB zone %s expired (retention cap)", zone.id)

    # -- position handling --------------------------------------------------
    def _unrealized(self, pos: _Position, price: float) -> float:
        cfg = self.config
        qty = len(pos.filled) * cfg.lot_per_layer * cfg.contract_multiplier
        diff = price - pos.avg_entry
        return qty * diff if pos.direction == "long" else -qty * diff

    def _advance_position(
        self, pos: _Position, candle: Candle, i: int,
        wallet: Wallet, trades: list[Trade],
    ) -> bool:
        """Fill reachable layers, then check liquidation, then TP."""
        cfg = self.config
        # 1) layer fills (including the probe layer on the entry candle)
        while len(pos.filled) < len(pos.prices):
            price = pos.prices[len(pos.filled)]
            reachable = candle.low <= price if pos.direction == "long" else candle.high >= price
            if not reachable:
                break
            fill = self._entry_fill_price(pos.direction, price)
            pos.filled.append(fill)
            notional = cfg.lot_per_layer * cfg.contract_multiplier * fill
            pos.entry_fees += notional * cfg.fee_rate
            logger.debug("layer %d filled at %.6f (candle %d)", len(pos.filled), fill, i)

        if not pos.filled:
            return False

        # funding / overnight interest for each candle held after entry
        if i > pos.entry_index and cfg.funding_rate_per_candle:
            qty = len(pos.filled) * cfg.lot_per_layer * cfg.contract_multiplier
            pos.funding += qty * pos.avg_entry * cfg.funding_rate_per_candle

        # 2) liquidation at the worst price of the candle
        worst = candle.low if pos.direction == "long" else candle.high
        unrealized = self._unrealized(pos, worst)
        equity = wallet.balance - pos.entry_fees - pos.funding
        if is_liquidated(unrealized, equity):
            qty = len(pos.filled) * cfg.lot_per_layer * cfg.contract_multiplier
            move = equity / qty if qty else 0.0
            liq_price = pos.avg_entry - move if pos.direction == "long" else pos.avg_entry + move
            self._close(pos, i, max(liq_price, 0.0), "liquidation", wallet, trades)
            return True

        # 3) take-profit at the best price of the candle
        lots = len(pos.filled) * cfg.lot_per_layer
        tp = take_profit_price(pos.direction, pos.avg_entry, lots,
                               cfg.contract_multiplier, cfg.leverage,
                               cfg.take_profit_roi)
        best = candle.high if pos.direction == "long" else candle.low
        hit = best >= tp if pos.direction == "long" else best <= tp
        if hit:
            self._close(pos, i, tp, "take_profit", wallet, trades)
            return True
        return False

    def _close(
        self, pos: _Position, i: int, raw_exit: float, reason: str,
        wallet: Wallet, trades: list[Trade],
    ) -> None:
        cfg = self.config
        exit_price = self._exit_fill_price(pos.direction, raw_exit) if raw_exit > 0 else 0.0
        lots = len(pos.filled) * cfg.lot_per_layer
        qty = lots * cfg.contract_multiplier
        diff = exit_price - pos.avg_entry
        gross = qty * diff if pos.direction == "long" else -qty * diff
        exit_fee = qty * exit_price * cfg.fee_rate
        fees = pos.entry_fees + exit_fee
        pnl = gross - fees - pos.funding

        wallet.apply_pnl(pnl)
        trades.append(
            Trade(
                id=len(trades) + 1,
                zone_id=pos.zone.id,
                zone_kind=pos.zone.kind,
                direction=pos.direction,
                entry_index=pos.entry_index,
                exit_index=i,
                avg_entry_price=pos.avg_entry,
                exit_price=exit_price,
                lots=lots,
                filled_layers=len(pos.filled),
                total_layers=len(pos.prices),
                pnl=pnl,
                fees=fees,
                funding=pos.funding,
                exit_reason=reason,
                trend_strength=pos.trend,
                layer_prices=list(pos.filled),
            )
        )
        logger.debug("closed %s trade #%d pnl %.2f", reason, len(trades), pnl)
        if reason == "liquidation" or wallet.balance <= 0:
            wallet.replenish_after_liquidation()
        else:
            wallet.maybe_withdraw()
