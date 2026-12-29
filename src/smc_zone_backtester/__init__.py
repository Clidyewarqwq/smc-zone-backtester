"""smc-zone-backtester: layered FVG / order-block zone backtesting.

Pure standard library, Python >= 3.10. See ``docs/strategy.md`` for the
strategy specification and ``docs/overfitting.md`` for its known risks.
"""

from .config import StrategyConfig
from .data import generate_synthetic, load_csv
from .engine import BacktestEngine, BacktestResult, Wallet
from .exceptions import ConfigError, DataError, SMCError, ValidationError
from .indicators import detect_fvg, detect_order_blocks, detect_zones
from .metrics import compute_metrics
from .html_report import render_html_report, write_html_report
from .models import Candle, Trade, Zone
from .montecarlo import MonteCarloResult, bootstrap_trades, shuffle_equity
from .optimization import WalkForwardResult, parameter_grid, walk_forward_optimize
from .orderflow import (Sweep, candle_delta, cumulative_delta, detect_sweeps, liquidity_pools)
from .plugins import Signal, list_plugins, register_plugin, run_plugins
from .timeframe import filter_zones_by_bias, htf_bias, mtf_confluence, resample
from .validation import DataQualityReport, validate_candles

__version__ = "0.2.0"

__all__ = [
    "BacktestEngine",
    "BacktestResult",
    "Candle",
    "ConfigError",
    "DataError",
    "SMCError",
    "StrategyConfig",
    "Trade",
    "ValidationError",
    "Wallet",
    "Zone",
    "__version__",
    "compute_metrics",
    "detect_fvg",
    "detect_order_blocks",
    "detect_zones",
    "generate_synthetic",
    "load_csv", "resample", "htf_bias", "mtf_confluence", "filter_zones_by_bias",
    "Sweep", "candle_delta", "cumulative_delta", "detect_sweeps", "liquidity_pools",
    "validate_candles", "DataQualityReport", "parameter_grid", "walk_forward_optimize",
    "WalkForwardResult", "bootstrap_trades", "shuffle_equity", "MonteCarloResult",
    "Signal", "register_plugin", "list_plugins", "run_plugins",
    "render_html_report", "write_html_report",
]
