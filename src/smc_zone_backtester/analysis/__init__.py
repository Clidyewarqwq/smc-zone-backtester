"""Analysis layer: pure functions over candles (indicators, order flow,
multi-timeframe, validation). Depends on core only; never trades."""
from ..indicators import detect_fvg, detect_order_blocks, detect_zones
from ..orderflow import (FootprintBar, LiquidityPool, ProfileBin, Sweep,
                         absorption_score, candle_delta, cumulative_delta,
                         cvd_slope, delta_divergence, detect_sweeps,
                         displacement, enriched_sweeps, footprint_proxy,
                         liquidity_pools, orderflow_profile, sweep_quality)
from ..timeframe import (Confluence, audit_no_lookahead,
                         closed_htf_bars_available, filter_zones_by_bias,
                         htf_available_at, htf_bias, mtf_confluence, resample)
from ..validation import DataQualityReport, validate_candles

__all__ = [n for n in dir() if not n.startswith("_")]
