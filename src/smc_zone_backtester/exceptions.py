"""Custom exception hierarchy for smc-zone-backtester."""


class SMCError(Exception):
    """Base class for all errors raised by this package."""


class ValidationError(SMCError, ValueError):
    """A model object (candle, zone, trade) failed validation."""


class ConfigError(SMCError, ValueError):
    """Configuration is missing, malformed, or out of range."""


class DataError(SMCError, ValueError):
    """Input market data is missing, malformed, or inconsistent."""
