"""End-to-end 0.2.0 demo: validate -> MTF -> plugins -> backtest -> WF -> MC -> HTML."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from smc_zone_backtester import (BacktestEngine, StrategyConfig, bootstrap_trades,
    detect_sweeps, generate_synthetic, mtf_confluence, render_html_report,
    run_plugins, validate_candles, walk_forward_optimize)
from smc_zone_backtester.report import build_report

candles = generate_synthetic(1200, seed=42)
print("data quality:", json.dumps(validate_candles(candles).to_dict()))
print("MTF confluence (last):", mtf_confluence(candles, [4, 12, 48])[-1].to_dict())
print("liquidity sweeps:", len(detect_sweeps(candles)))
print("plugin signals:", len(run_plugins(candles)))
cfg = StrategyConfig(); result = BacktestEngine(cfg).run(candles)
report = build_report(result, cfg, len(candles))
report["monte_carlo"] = bootstrap_trades([t.pnl for t in result.trades] or [0.0],
                                         n_simulations=500, block_size=3).to_dict()
wf = walk_forward_optimize(candles, cfg, {"layers": [3, 5], "take_profit_roi": [0.3, 0.5]},
                           train_size=600, test_size=200)
report["walk_forward"] = {k: wf.to_dict()[k] for k in ("oos_total_pnl", "oos_trades", "expectancy_decay", "param_stability")}
print(json.dumps(report["walk_forward"], indent=2))
print("monte carlo:", json.dumps(report["monte_carlo"], indent=2))
open("advanced_report.html", "w", encoding="utf-8").write(render_html_report(report, result.equity_curve))
print("wrote advanced_report.html")
