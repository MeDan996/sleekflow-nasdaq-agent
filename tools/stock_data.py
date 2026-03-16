"""
tools/stock_data.py
-------------------
Tool that dynamically fetches today's top stock gainer across all US markets
using the Yahoo Finance built-in day_gainers screener via yfinance.

Robustness features:
  - Exponential-backoff retries via tenacity (handles rate limits / transient errors)
  - Fallback screener sources: day_gainers → most_actives → manual NASDAQ sample
  - Data validation before returning results to the agent
"""

import logging
import time

import yfinance as yf
from langchain_core.tools import tool
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

# Yahoo Finance exchange codes for NASDAQ tiers
_NASDAQ_EXCHANGES = {"NMS", "NGM", "NCM"}

# Ordered list of screener names to try as fallbacks
_SCREENER_SOURCES = ["day_gainers", "most_actives"]

# Small fallback ticker list used as a last resort when all screeners fail
_FALLBACK_TICKERS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA"]


# ---------------------------------------------------------------------------
# Retry decorator — catches network/rate-limit errors, backs off exponentially
# ---------------------------------------------------------------------------
_RETRYABLE = (Exception,)  # broaden to catch yfinance HTTPError etc.

_retry = retry(
    retry=retry_if_exception_type(_RETRYABLE),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_quote(quote: dict) -> list[str]:
    """Return a list of validation error strings (empty = valid)."""
    errors: list[str] = []
    symbol = quote.get("symbol", "")
    if not symbol:
        errors.append("missing symbol")

    price = quote.get("regularMarketPrice")
    if price is None or not isinstance(price, (int, float)) or price <= 0:
        errors.append(f"invalid regularMarketPrice: {price!r}")

    pct = quote.get("regularMarketChangePercent")
    if pct is None or not isinstance(pct, (int, float)):
        errors.append(f"invalid regularMarketChangePercent: {pct!r}")

    prev = quote.get("regularMarketPreviousClose")
    if prev is None or not isinstance(prev, (int, float)) or prev <= 0:
        errors.append(f"invalid regularMarketPreviousClose: {prev!r}")

    return errors


@_retry
def _fetch_screener(name: str, count: int = 50) -> list[dict]:
    """Fetch quotes from a Yahoo Finance screener with retry on failure."""
    logger.info("Querying Yahoo Finance screener '%s' (count=%d)...", name, count)
    result = yf.screen(name, count=count)
    return result.get("quotes", [])


def _best_nasdaq_quote_from_screener(screener_name: str) -> dict | None:
    """
    Try a single screener and return the best validated NASDAQ quote, or None.
    """
    try:
        quotes = _fetch_screener(screener_name)
    except Exception as exc:
        logger.warning("Screener '%s' failed after retries: %s", screener_name, exc)
        return None

    nasdaq_quotes = [q for q in quotes if q.get("exchange") in _NASDAQ_EXCHANGES]
    if not nasdaq_quotes:
        logger.warning("Screener '%s' returned no NASDAQ quotes.", screener_name)
        return None

    for quote in nasdaq_quotes:
        errors = _validate_quote(quote)
        if not errors:
            return quote
        logger.warning(
            "Quote for %s from '%s' failed validation: %s",
            quote.get("symbol", "?"),
            screener_name,
            ", ".join(errors),
        )

    logger.warning("All NASDAQ quotes from '%s' failed validation.", screener_name)
    return None


@_retry
def _fetch_ticker_info(symbol: str) -> dict:
    """Fetch fast_info for a single ticker with retry."""
    ticker = yf.Ticker(symbol)
    info = ticker.fast_info
    return {
        "symbol": symbol,
        "exchange": getattr(info, "exchange", ""),
        "regularMarketPrice": getattr(info, "last_price", None),
        "regularMarketPreviousClose": getattr(info, "previous_close", None),
        "regularMarketChangePercent": (
            ((info.last_price - info.previous_close) / info.previous_close * 100)
            if getattr(info, "last_price", None) and getattr(info, "previous_close", None)
            else None
        ),
        "longName": getattr(ticker, "info", {}).get("longName", symbol),
    }


def _best_nasdaq_quote_from_fallback_tickers() -> dict | None:
    """
    Last-resort fallback: manually fetch a small list of well-known NASDAQ
    tickers and return the one with the highest % gain today.
    """
    logger.info("Using fallback ticker list: %s", _FALLBACK_TICKERS)
    candidates: list[dict] = []
    for sym in _FALLBACK_TICKERS:
        try:
            quote = _fetch_ticker_info(sym)
            errors = _validate_quote(quote)
            if errors:
                logger.warning("Fallback ticker %s failed validation: %s", sym, errors)
                continue
            candidates.append(quote)
        except Exception as exc:
            logger.warning("Could not fetch fallback ticker %s: %s", sym, exc)

    if not candidates:
        return None

    return max(candidates, key=lambda q: q.get("regularMarketChangePercent", float("-inf")))


# ---------------------------------------------------------------------------
# Public tool — keyword search / symbol resolution
# ---------------------------------------------------------------------------

@tool
def search_stock_by_keyword(query: str) -> str:
    """
    Resolves an ambiguous company name, partial ticker, or keyword to a
    confirmed NASDAQ stock symbol and company name using Yahoo Finance search.

    Use this tool when:
    - `get_top_nasdaq_gainer` returns an error or an unrecognised/unexpected symbol.
    - You need to verify that a ticker symbol is valid before running analysis.
    - A company name is known but the exact ticker is uncertain.

    Args:
        query: A company name, partial ticker, or descriptive keyword
               (e.g. "Nvidia", "NVDA", "electric vehicle maker").

    Returns:
        Up to 5 matching results with symbol, company name, exchange, and type;
        or an error message if no results are found.
    """
    if not query or not query.strip():
        return "Error: query must be a non-empty string."

    try:
        logger.info("Searching Yahoo Finance for query: %r", query)
        search = yf.Search(query.strip(), max_results=10)
        quotes: list[dict] = search.quotes  # type: ignore[attr-defined]
    except Exception as exc:
        logger.error("search_stock_by_keyword failed for %r: %s", query, exc)
        return f"Error searching for '{query}': {exc}"

    if not quotes:
        return f"No results found for '{query}'. Try a different company name or ticker symbol."

    # Prefer NASDAQ results; fall back to all results if none are NASDAQ-listed
    nasdaq_quotes = [q for q in quotes if q.get("exchange") in _NASDAQ_EXCHANGES]
    candidates = nasdaq_quotes if nasdaq_quotes else quotes

    lines = [f"Search results for '{query}':"]
    for q in candidates[:5]:
        sym = q.get("symbol", "?")
        name = q.get("longname") or q.get("shortname") or "N/A"
        exchange = q.get("exchange", "N/A")
        q_type = q.get("quoteType", "N/A")
        lines.append(f"  {sym:10s}  {name}  [{exchange}, {q_type}]")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public tool — top NASDAQ gainer
# ---------------------------------------------------------------------------

@tool
def get_top_nasdaq_gainer() -> str:
    """
    Fetches the top-performing NASDAQ stock for the current trading day,
    measured by the highest percentage increase from the previous closing price.

    Uses the Yahoo Finance day_gainers screener as the primary source, with
    automatic fallback to the most_actives screener and then a curated ticker
    list if earlier sources fail or return invalid data.

    All network calls are retried with exponential backoff to handle transient
    rate limits or connectivity issues. Each quote is validated for required
    numeric fields before being returned.

    Returns the stock symbol, company name, previous close, current price,
    and today's percentage gain.
    """
    top: dict | None = None

    # --- Primary + secondary screener sources ---
    for source in _SCREENER_SOURCES:
        top = _best_nasdaq_quote_from_screener(source)
        if top:
            logger.info("Got valid quote from screener '%s': %s", source, top.get("symbol"))
            break
        logger.warning("No valid quote from screener '%s', trying next source...", source)

    # --- Last-resort: manual ticker fetch ---
    if top is None:
        logger.warning("All screeners exhausted. Falling back to manual ticker list.")
        top = _best_nasdaq_quote_from_fallback_tickers()

    if top is None:
        return (
            "Error: Could not retrieve a valid NASDAQ gainer from any data source. "
            "Markets may be closed or Yahoo Finance may be temporarily unavailable."
        )

    symbol: str = top.get("symbol", "N/A")
    company_name: str = (
        top.get("longName")
        or top.get("shortName")
        or top.get("displayName")
        or symbol
    )
    prev_close: float = top.get("regularMarketPreviousClose", 0.0)
    current_price: float = top.get("regularMarketPrice", 0.0)
    pct_change: float = top.get("regularMarketChangePercent", 0.0)

    return (
        f"Top Stock Gainer Today:\n"
        f"Symbol: {symbol}\n"
        f"Company: {company_name}\n"
        f"Previous Close: ${prev_close:.2f}\n"
        f"Current Price:  ${current_price:.2f}\n"
        f"Percentage Change: +{pct_change:.2f}%"
    )
