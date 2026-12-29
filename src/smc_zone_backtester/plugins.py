"""Pluggable signal strategies.

A plugin is any object with ``name`` and ``generate(candles) -> list[Signal]``.
Register custom plugins at runtime; built-ins cover sweep reversal,
momentum breakout and mean reversion so the engine/report stack can be
exercised without the zone strategy.
"""
from __future__ import annotations
import statistics
from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from .exceptions import ValidationError
from .models import Candle
from .orderflow import detect_sweeps

@dataclass(frozen=True)
class Signal:
    index: int; direction: str; strategy: str; strength: float = 1.0; reason: str = ""
    def __post_init__(self) -> None:
        if self.direction not in ("long", "short"): raise ValidationError(f"bad direction {self.direction!r}")
        if self.index < 0: raise ValidationError("index must be >= 0")
    def to_dict(self) -> dict: return dict(self.__dict__)

@runtime_checkable
class StrategyPlugin(Protocol):
    name: str
    def generate(self, candles: list[Candle]) -> list[Signal]: ...

_REGISTRY: dict[str, StrategyPlugin] = {}

def register_plugin(plugin: StrategyPlugin, *, replace: bool = False) -> StrategyPlugin:
    if not getattr(plugin, "name", None) or not callable(getattr(plugin, "generate", None)):
        raise ValidationError("plugin needs a name and generate(candles)")
    if plugin.name in _REGISTRY and not replace:
        raise ValidationError(f"plugin {plugin.name!r} already registered")
    _REGISTRY[plugin.name] = plugin; return plugin

def get_plugin(name: str) -> StrategyPlugin:
    if name not in _REGISTRY: raise ValidationError(f"unknown plugin {name!r}; have {sorted(_REGISTRY)}")
    return _REGISTRY[name]

def list_plugins() -> list[str]: return sorted(_REGISTRY)

def run_plugins(candles: list[Candle], names: list[str] | None = None) -> list[Signal]:
    """Run plugins, merge signals, drop exact (index, direction, strategy) dupes."""
    chosen = names or list_plugins(); seen, out = set(), []
    for name in chosen:
        for sig in get_plugin(name).generate(candles):
            key = (sig.index, sig.direction, sig.strategy)
            if key not in seen: seen.add(key); out.append(sig)
    return sorted(out, key=lambda s: (s.index, s.strategy))

class SweepReversalPlugin:
    name = "sweep_reversal"
    def __init__(self, lookback: int = 20, min_wick_ratio: float = 0.5, min_volume_ratio: float = 0.0):
        self.lookback, self.min_wick_ratio, self.min_volume_ratio = lookback, min_wick_ratio, min_volume_ratio
    def generate(self, candles: list[Candle]) -> list[Signal]:
        return [Signal(s.index, s.direction, self.name, min(2.0, s.volume_ratio),
                       f"{s.side} sweep of {s.level:.4f}")
                for s in detect_sweeps(candles, lookback=self.lookback, min_wick_ratio=self.min_wick_ratio)
                if s.volume_ratio >= self.min_volume_ratio]

class MomentumBreakoutPlugin:
    name = "momentum_breakout"
    def __init__(self, lookback: int = 20): self.lookback = lookback
    def generate(self, candles: list[Candle]) -> list[Signal]:
        out = []
        for i in range(self.lookback, len(candles)):
            prior = candles[i - self.lookback:i]; c = candles[i]
            if c.close > max(x.high for x in prior): out.append(Signal(i, "long", self.name, c.body_ratio, "range breakout up"))
            elif c.close < min(x.low for x in prior): out.append(Signal(i, "short", self.name, c.body_ratio, "range breakout down"))
        return out

class MeanReversionPlugin:
    name = "mean_reversion"
    def __init__(self, lookback: int = 20, z_threshold: float = 2.0):
        self.lookback, self.z_threshold = lookback, z_threshold
    def generate(self, candles: list[Candle]) -> list[Signal]:
        out = []; closes = [c.close for c in candles]
        for i in range(self.lookback, len(candles)):
            win = closes[i - self.lookback:i]; sd = statistics.pstdev(win)
            if sd == 0: continue
            z = (closes[i] - statistics.fmean(win)) / sd
            if z <= -self.z_threshold: out.append(Signal(i, "long", self.name, abs(z), f"z={z:.2f}"))
            elif z >= self.z_threshold: out.append(Signal(i, "short", self.name, abs(z), f"z={z:.2f}"))
        return out

for _p in (SweepReversalPlugin(), MomentumBreakoutPlugin(), MeanReversionPlugin()):
    register_plugin(_p)

# --- 0.3.0: dynamic plugin loading + manifest validation ---

def validate_plugin(plugin) -> dict:
    """Structural check of the plugin contract; returns a manifest dict."""
    name = getattr(plugin, "name", None)
    if not isinstance(name, str) or not name.strip():
        raise ValidationError("plugin needs a non-empty string name")
    if not callable(getattr(plugin, "generate", None)):
        raise ValidationError(f"plugin {name!r} needs generate(candles)")
    return {"name": name, "type": type(plugin).__name__,
            "module": type(plugin).__module__,
            "version": str(getattr(plugin, "version", "0")),
            "description": str(getattr(plugin, "description", ""))}

def load_plugin(spec: str, *, replace: bool = False):
    """Load ``module:attr`` (instance, class, or factory) and register it.

    Example: ``load_plugin("my_strategies:SweepV2")``.  Loading code is
    executing code -- only load specs you trust.
    """
    import importlib
    if ":" not in spec:
        raise ValidationError("spec must be 'module:attr'")
    mod_name, attr = spec.split(":", 1)
    try:
        obj = getattr(importlib.import_module(mod_name), attr)
    except (ImportError, AttributeError) as exc:
        raise ValidationError(f"cannot load plugin {spec!r}: {exc}") from exc
    plugin = obj() if isinstance(obj, type) else obj
    validate_plugin(plugin)
    return register_plugin(plugin, replace=replace)

def plugin_manifests() -> list[dict]:
    return [validate_plugin(get_plugin(n)) for n in list_plugins()]
