"""Strategy configuration: a validated dataclass plus JSON loading."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .exceptions import ConfigError


@dataclass
class StrategyConfig:
    """All tunable parameters of the SMC layered-zone strategy.

    Defaults mirror the reference setup: 5 layers per zone (hard cap 20),
    fixed lot size per layer, take-profit at a fixed ROI on filled margin.
    """

    initial_capital: float = 10_000.0
    leverage: float = 10.0
    contract_multiplier: float = 1.0
    lot_per_layer: float = 0.1
    layers: int = 5
    max_layers: int = 20
    take_profit_roi: float = 0.5
    fee_rate: float = 0.0005
    slippage_bps: float = 1.0
    funding_rate_per_candle: float = 0.0
    fvg_min_body_ratio: float = 0.3
    ob_internal_window: int = 5
    ob_swing_window: int = 50
    ob_keep: int = 5
    withdrawal_multiplier: float = 2.0
    trend_lookback: int = 20
    enable_fvg: bool = True
    enable_ob: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        def fail(msg: str) -> None:
            raise ConfigError(msg)

        if self.initial_capital <= 0:
            fail("initial_capital must be > 0")
        if self.leverage <= 0:
            fail("leverage must be > 0")
        if self.contract_multiplier <= 0:
            fail("contract_multiplier must be > 0")
        if self.lot_per_layer <= 0:
            fail("lot_per_layer must be > 0")
        if not isinstance(self.layers, int) or isinstance(self.layers, bool) or self.layers < 1:
            fail("layers must be an integer >= 1")
        if not isinstance(self.max_layers, int) or not (1 <= self.max_layers <= 20):
            fail("max_layers must be an integer within [1, 20]")
        if self.take_profit_roi <= 0:
            fail("take_profit_roi must be > 0")
        if not (0 <= self.fee_rate < 1):
            fail("fee_rate must be within [0, 1)")
        if not (0 <= self.slippage_bps < 10_000):
            fail("slippage_bps must be within [0, 10000)")
        if not (-1 < self.funding_rate_per_candle < 1):
            fail("funding_rate_per_candle must be within (-1, 1)")
        if not (0 <= self.fvg_min_body_ratio <= 1):
            fail("fvg_min_body_ratio must be within [0, 1]")
        if self.ob_internal_window < 1 or self.ob_swing_window < 1:
            fail("order-block windows must be >= 1")
        if self.ob_swing_window < self.ob_internal_window:
            fail("ob_swing_window must be >= ob_internal_window")
        if self.ob_keep < 1:
            fail("ob_keep must be >= 1")
        if self.withdrawal_multiplier <= 1:
            fail("withdrawal_multiplier must be > 1")
        if self.trend_lookback < 1:
            fail("trend_lookback must be >= 1")
        if not self.enable_fvg and not self.enable_ob:
            fail("at least one of enable_fvg / enable_ob must be true")

    @property
    def effective_layers(self) -> int:
        """Requested layers clamped to the hard cap."""
        return max(1, min(self.layers, self.max_layers))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "StrategyConfig":
        if not isinstance(data, dict):
            raise ConfigError(f"config must be a JSON object, got {type(data).__name__}")
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ConfigError(f"unknown config key(s): {', '.join(unknown)}")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ConfigError(str(exc)) from exc

    @classmethod
    def from_json_file(cls, path: str | Path) -> "StrategyConfig":
        p = Path(path)
        try:
            text = p.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(f"cannot read config file {p}: {exc}") from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON in {p}: {exc}") from exc
        return cls.from_dict(data)
