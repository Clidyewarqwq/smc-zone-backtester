"""Self-contained HTML report (inline CSS + SVG, no external assets)."""
from __future__ import annotations
import html
from pathlib import Path

def _svg_polyline(values: list[float], *, width: int = 900, height: int = 220, color: str = "#2563eb") -> str:
    if len(values) < 2: return "<p>No equity curve.</p>"
    lo, hi = min(values), max(values); span = (hi - lo) or 1.0
    pts = " ".join(f"{i * width / (len(values) - 1):.1f},{height - 8 - (v - lo) / span * (height - 16):.1f}"
                   for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">'
            f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{pts}"/></svg>'
            f"<p>min {lo:,.2f} &middot; max {hi:,.2f} &middot; last {values[-1]:,.2f}</p>")

def _drawdown(equity: list[float]) -> list[float]:
    out, peak = [], float("-inf")
    for v in equity: peak = max(peak, v); out.append(v - peak)
    return out

def render_html_report(report: dict, equity_curve: list[float] | None = None,
                       *, title: str = "SMC Zone Backtest Report", max_trades: int = 200) -> str:
    m, w = report.get("metrics", {}), report.get("wallet", {})
    equity = equity_curve or report.get("equity_curve") or []
    cards = "".join(f'<div class="card"><span>{html.escape(str(k))}</span><b>{html.escape(str(v))}</b></div>'
                    for k, v in [("Trades", m.get("total_trades")), ("Win rate", m.get("win_rate")),
                                 ("Expectancy", m.get("expectancy")), ("Total PnL", m.get("total_pnl")),
                                 ("Profit factor", m.get("profit_factor")), ("Sharpe", m.get("sharpe_ratio")),
                                 ("Max drawdown", m.get("max_drawdown")), ("Liquidations", m.get("liquidations")),
                                 ("Balance", w.get("balance")), ("Net profit", w.get("net_profit"))])
    rows = "".join("<tr>" + "".join(f"<td>{html.escape(str(t.get(k, '')))}</td>"
                   for k in ("id", "zone_kind", "direction", "avg_entry_price", "exit_price",
                             "filled_layers", "pnl", "exit_reason")) + "</tr>"
                   for t in report.get("trades", [])[:max_trades])
    extra = ""
    for key in ("data_quality", "monte_carlo", "walk_forward"):
        if key in report:
            extra += f"<h2>{html.escape(key.replace('_', ' ').title())}</h2><pre>{html.escape(str(report[key]))}</pre>"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title)}</title><style>
body{{font-family:system-ui,sans-serif;margin:2rem;color:#111827;background:#f9fafb}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.75rem}}
.card{{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:.75rem}}
.card span{{display:block;color:#6b7280;font-size:.8rem}} table{{border-collapse:collapse;background:#fff}}
td,th{{border:1px solid #e5e7eb;padding:.35rem .6rem;text-align:right}} pre{{overflow:auto;background:#fff;padding:1rem}}
</style></head><body><h1>{html.escape(title)}</h1>
<p>Candles: {html.escape(str(report.get('candles', '')))} &middot; Zones: {html.escape(str(report.get('zones_total', '')))}
/ touched {html.escape(str(report.get('zones_touched', '')))}</p>
<div class="cards">{cards}</div><h2>Equity curve</h2>{_svg_polyline(equity)}
<h2>Drawdown</h2>{_svg_polyline(_drawdown(equity), color="#dc2626")}{extra}
<h2>Trades (first {max_trades})</h2><table><tr><th>id</th><th>zone</th><th>dir</th><th>entry</th>
<th>exit</th><th>layers</th><th>pnl</th><th>reason</th></tr>{rows}</table>
<p><em>Past backtest performance does not predict future results.</em></p></body></html>"""

def write_html_report(path: str | Path, report: dict, equity_curve: list[float] | None = None, **kw) -> Path:
    p = Path(path); p.write_text(render_html_report(report, equity_curve, **kw), encoding="utf-8"); return p
