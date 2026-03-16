"""
tools/chart_tool.py
--------------------
Tool that produces a QuickChart.io chart image URL from a series of
(date-label, price) pairs.

QuickChart is a free, open-source chart-image service that requires no API key.
The chart configuration is URL-encoded into a single GET request — the returned
URL can be embedded directly in an HTML <img> tag inside an email.
"""

import json
import logging
import urllib.parse

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

_QUICKCHART_BASE = "https://quickchart.io/chart"
# Keep the URL short enough for email clients (QuickChart supports up to ~8 KB)
_MAX_DATA_POINTS = 30


@tool
def generate_chart_url(labels: list[str], prices: list[float], symbol: str) -> str:
    """
    Generates a QuickChart.io URL for a line chart of stock closing prices.

    The URL can be embedded in an HTML email as an <img src="..."> tag — no
    API key or authentication is required.

    Args:
        labels:  List of date strings for the X-axis (e.g. ["2026-03-09", ...]).
                 Must be the same length as `prices`.
        prices:  List of closing prices (floats) corresponding to each label.
        symbol:  Stock ticker symbol used as the chart title.

    Returns:
        A fully-formed QuickChart.io URL string, or an error message if the
        input is invalid.
    """
    if not labels or not prices:
        return "Error: labels and prices must be non-empty lists."
    if len(labels) != len(prices):
        return (
            f"Error: labels ({len(labels)}) and prices ({len(prices)}) "
            "must have the same length."
        )

    # Truncate to avoid hitting URL length limits
    labels = labels[-_MAX_DATA_POINTS:]
    prices = prices[-_MAX_DATA_POINTS:]

    # Round prices for a cleaner chart
    prices = [round(p, 2) for p in prices]

    chart_config = {
        "type": "line",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": f"{symbol} Close ($)",
                    "data": prices,
                    "fill": False,
                    "borderColor": "rgb(54, 162, 235)",
                    "backgroundColor": "rgba(54, 162, 235, 0.1)",
                    "tension": 0.3,
                    "pointRadius": 4,
                }
            ],
        },
        "options": {
            "plugins": {
                "title": {
                    "display": True,
                    "text": f"{symbol} — {len(prices)}-Day Closing Prices",
                }
            },
            "scales": {
                "y": {"title": {"display": True, "text": "Price (USD)"}},
                "x": {"title": {"display": True, "text": "Date"}},
            },
        },
    }

    encoded = urllib.parse.quote(json.dumps(chart_config, separators=(",", ":")))
    url = f"{_QUICKCHART_BASE}?c={encoded}&w=600&h=300&bkg=white"

    logger.info("Generated chart URL for %s (%d data points)", symbol, len(prices))
    return url
