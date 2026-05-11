import numpy as np
import pandas as pd


def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi


def compute_sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(window=period).mean()


def compute_macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema_fast = series.ewm(span=fast).mean()
    ema_slow = series.ewm(span=slow).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def compute_bollinger(
    series: pd.Series, period: int = 20, std: int = 2
) -> tuple[pd.Series, pd.Series]:
    sma = compute_sma(series, period)
    rolling_std = series.rolling(window=period).std()
    upper = sma + (rolling_std * std)
    lower = sma - (rolling_std * std)
    return upper, lower


def compute_all(df: pd.DataFrame, config: dict) -> dict[str, pd.Series]:
    close = df["Close"]
    volume = df["Volume"]

    an = config.get("analysis", {})
    rsi_period = an.get("rsi_period", 14)
    sma_fast = an.get("sma_fast", 50)
    sma_slow = an.get("sma_slow", 200)
    bb_period = an.get("bb_period", 20)
    bb_std = an.get("bb_std", 2)

    macd_line, macd_signal, macd_hist = compute_macd(close)
    bb_upper, bb_lower = compute_bollinger(close, bb_period, bb_std)

    return {
        "rsi": compute_rsi(close, rsi_period),
        "sma_fast": compute_sma(close, sma_fast),
        "sma_slow": compute_sma(close, sma_slow),
        "macd_line": macd_line,
        "macd_signal": macd_signal,
        "macd_hist": macd_hist,
        "bb_upper": bb_upper,
        "bb_lower": bb_lower,
        "volume_sma": compute_sma(volume, 20),
    }
