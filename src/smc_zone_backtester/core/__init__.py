"""Core layer: domain models, config, exceptions, event stream.

Dependency rule: core imports nothing from analysis/runtime/reporting.
"""
from ..config import StrategyConfig
from ..exceptions import ConfigError, DataError, SMCError, ValidationError
from ..models import Candle, Trade, Zone
from .events import (Event, EventBus, assert_no_lookahead, check_stream,
                     events_from_candles, events_from_result,
                     events_from_signals, events_from_sweeps, events_from_zones)

__all__ = ["Candle", "Trade", "Zone", "StrategyConfig", "SMCError",
           "ConfigError", "DataError", "ValidationError", "Event", "EventBus",
           "assert_no_lookahead", "check_stream", "events_from_candles",
           "events_from_zones", "events_from_sweeps", "events_from_signals",
           "events_from_result"]
