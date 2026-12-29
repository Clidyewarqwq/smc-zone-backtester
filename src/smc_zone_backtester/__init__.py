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
from .models import Candle, Trade, Zone

__version__ = "0.1.0"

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
    "load_csv",
]
