from __future__ import annotations
import yfinance as yf

INDEX_SYMBOLS = {
    "swedish": "^OMXS30",
    "us": "^GSPC",
}

TICKER_ALIAS_MAP = {
    "BRAV-B.ST": "BRAV.ST",
    "BRAV-A.ST": "BRAV.ST",
    "PNDORA.ST": "PNDORA.CO",
    "PANDORA.ST": "PNDORA.CO",
    "PANDORA.CO": "PNDORA.CO",
    "VCAR-B.ST": "VOLCAR-B.ST",
    "VCAR.ST": "VOLCAR-B.ST",
}


def normalize_ticker(ticker: str) -> str:
    ticker = ticker.strip().upper()
    return TICKER_ALIAS_MAP.get(ticker, ticker)


def fetch_history(ticker_symbol: str, period: str = "1mo", interval: str = "1d"):
    ticker_symbol = normalize_ticker(ticker_symbol)
    if not ticker_symbol:
        return None

    ticker = yf.Ticker(ticker_symbol)
    history = ticker.history(period=period, interval=interval)
    if history.empty or "Close" not in history.columns:
        alt_symbol = TICKER_ALIAS_MAP.get(ticker_symbol)
        if alt_symbol and alt_symbol != ticker_symbol:
            ticker = yf.Ticker(alt_symbol)
            history = ticker.history(period=period, interval=interval)

    if history.empty or "Close" not in history.columns:
        return None

    return history


def fetch_stock_data(ticker_symbol: str, days: int):
    if days <= 0:
        return None
    return fetch_history(ticker_symbol, period=f"{days}d", interval="1d")


def fetch_index_data(index_symbol: str, days: int):
    return fetch_stock_data(index_symbol, days)


def calculate_price_change(history, lookback_days: int):
    if history is None or history.empty or lookback_days <= 0:
        return None

    close_prices = history["Close"].dropna()
    if len(close_prices) < 2:
        return None

    latest = close_prices.iloc[-1]
    start = close_prices.iloc[-min(len(close_prices), lookback_days + 1)]
    return (latest - start) / start if start != 0 else None


def fetch_stock_metrics(ticker_symbol: str) -> dict[str, float | None]:
    ticker_symbol = normalize_ticker(ticker_symbol)
    if not ticker_symbol:
        return {}

    ticker = yf.Ticker(ticker_symbol)
    info = ticker.info if hasattr(ticker, "info") else ticker.get_info()
    if not info:
        return {}

    return {
        "pe_ratio": info.get("trailingPE"),
        "forward_pe": info.get("forwardPE"),
        "peg_ratio": info.get("pegRatio"),
        "eps": info.get("epsTrailingTwelveMonths"),
        "dividend_yield": info.get("dividendYield"),
        "market_cap": info.get("marketCap"),
        "beta": info.get("beta"),
        "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
        "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
        "average_volume": info.get("averageVolume"),
    }


def summarize_performance(history):
    if history is None or history.empty:
        return {}

    return {
        "today": calculate_price_change(history, 1),
        "one_week": calculate_price_change(history, 5),
        "six_months": calculate_price_change(history, 126),
    }
