import time

import pandas as pd
import yfinance as yf


def fetch_data(
    ticker: str,
    period: str = "1y",
    interval: str = "1d",
    *,
    timeout: float = 30.0,
    retries: int = 2,
    backoff_base: float = 1.0,
) -> pd.DataFrame:
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        try:
            stock = yf.Ticker(ticker)
            df = stock.history(period=period, interval=interval, timeout=timeout)
            if df.empty:
                raise ValueError(f"No data found for ticker: {ticker}")
            return df
        except Exception as e:
            last_error = e
            if attempt < retries:
                time.sleep(backoff_base * (2**attempt))

    raise last_error  # type: ignore[misc]
