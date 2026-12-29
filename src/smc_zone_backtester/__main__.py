"""Allow ``python -m smc_zone_backtester ...``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
