"""Reporting layer: metrics + JSON/Markdown/HTML rendering. Read-only
over runtime results; contains no trading logic."""
from ..html_report import render_html_report, write_html_report
from ..metrics import compute_metrics
from ..report import build_report, render_markdown

__all__ = ["compute_metrics", "build_report", "render_markdown",
           "render_html_report", "write_html_report"]
