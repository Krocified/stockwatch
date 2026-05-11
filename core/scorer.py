import numpy as np
import pandas as pd


def score_ticker(
    ticker: str, indicators: dict[str, pd.Series], df: pd.DataFrame, config: dict
) -> dict:
    scoring_config = config.get("scoring", {})
    buy_threshold = scoring_config.get("strong_buy_threshold", 5)
    sell_threshold = scoring_config.get("strong_sell_threshold", -5)

    close = df["Close"]
    volume = df["Volume"]

    latest = {k: v.iloc[-1] if isinstance(v, pd.Series) else v for k, v in indicators.items()}

    score = 0

    # RSI
    rsi = latest.get("rsi")
    if rsi is not None and not (isinstance(rsi, float) and np.isnan(rsi)):
        if rsi < 30:
            score += 3
        elif rsi > 70:
            score -= 3

    # MACD histogram zero-line cross
    macd_hist = indicators.get("macd_hist")
    if macd_hist is not None and len(macd_hist) >= 2:
        prev, curr = macd_hist.iloc[-2], macd_hist.iloc[-1]
        if not pd.isna(prev) and not pd.isna(curr):
            if prev < 0 and curr > 0:
                score += 2
            elif prev > 0 and curr < 0:
                score -= 2

    # Bollinger position
    bb_lower = latest.get("bb_lower")
    bb_upper = latest.get("bb_upper")
    last_close = float(close.iloc[-1])
    if bb_lower is not None and bb_upper is not None:
        lower_ok = not (isinstance(bb_lower, float) and np.isnan(bb_lower))
        upper_ok = not (isinstance(bb_upper, float) and np.isnan(bb_upper))
        if lower_ok and upper_ok:
            if last_close < bb_lower:
                score += 2
            elif last_close > bb_upper:
                score -= 2

    # SMA crossover (golden/death cross)
    sma_fast = latest.get("sma_fast")
    sma_slow = latest.get("sma_slow")
    if sma_fast is not None and sma_slow is not None:
        fast_ok = not (isinstance(sma_fast, float) and np.isnan(sma_fast))
        slow_ok = not (isinstance(sma_slow, float) and np.isnan(sma_slow))
        if fast_ok and slow_ok:
            if sma_fast > sma_slow:
                score += 2
            elif sma_fast < sma_slow:
                score -= 2

    # Volume confirmation
    volume_sma = latest.get("volume_sma")
    last_volume = float(volume.iloc[-1])
    if volume_sma is not None and not (isinstance(volume_sma, float) and np.isnan(volume_sma)):
        if last_volume > volume_sma * 1.5:
            score += 1 if score > 0 else -1

    signal = "hold"
    if score >= buy_threshold:
        signal = "buy"
    elif score <= sell_threshold:
        signal = "sell"

    close_series = df["Close"]
    prev_close = float(close_series.iloc[-2]) if len(close_series) >= 2 else last_close
    change_pct = ((last_close - prev_close) / prev_close) * 100 if prev_close else 0
    direction = "▲" if change_pct >= 0 else "▼"

    return {
        "ticker": ticker,
        "score": score,
        "signal": signal,
        "latest_close": round(last_close, 2),
        "change_pct": round(change_pct, 2),
        "direction": direction,
        "latest_rsi": round(float(rsi), 2) if isinstance(rsi, (int, float)) and not np.isnan(rsi) else None,
    }
