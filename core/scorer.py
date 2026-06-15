import numpy as np
import pandas as pd


def _base_result(ticker: str, close, prev_close, rsi_val) -> dict:
    change_pct = ((close - prev_close) / prev_close) * 100 if prev_close else 0
    direction = "▲" if change_pct >= 0 else "▼"
    return {
        "ticker": ticker,
        "latest_close": round(close, 2),
        "change_pct": round(change_pct, 2),
        "direction": direction,
        "latest_rsi": round(float(rsi_val), 2) if isinstance(rsi_val, (int, float)) and not np.isnan(rsi_val) else None,
    }


def _signal(score, buy_threshold, sell_threshold):
    if score >= buy_threshold:
        return "buy"
    if score <= sell_threshold:
        return "sell"
    return "hold"


def score_weighted_vote(ticker, indicators, df, config) -> dict:
    scoring_config = config.get("scoring", {})
    buy_th = scoring_config.get("strong_buy_threshold", 5)
    sell_th = scoring_config.get("strong_sell_threshold", -5)

    close = df["Close"]
    volume = df["Volume"]
    latest = {k: v.iloc[-1] if isinstance(v, pd.Series) else v for k, v in indicators.items()}
    last_close = float(close.iloc[-1])
    score = 0
    detail = {}

    rsi = latest.get("rsi")
    if rsi is not None and not (isinstance(rsi, float) and np.isnan(rsi)):
        if rsi < 30:
            score += 3
            detail["rsi"] = 3
        elif rsi > 70:
            score -= 3
            detail["rsi"] = -3

    macd_hist = indicators.get("macd_hist")
    if macd_hist is not None and len(macd_hist) >= 2:
        prev, curr = macd_hist.iloc[-2], macd_hist.iloc[-1]
        if not pd.isna(prev) and not pd.isna(curr):
            if prev < 0 and curr > 0:
                score += 2
                detail["macd_cross"] = 2
            elif prev > 0 and curr < 0:
                score -= 2
                detail["macd_cross"] = -2

    bb_lower = latest.get("bb_lower")
    bb_upper = latest.get("bb_upper")
    if bb_lower is not None and bb_upper is not None:
        lower_ok = not (isinstance(bb_lower, float) and np.isnan(bb_lower))
        upper_ok = not (isinstance(bb_upper, float) and np.isnan(bb_upper))
        if lower_ok and upper_ok:
            if last_close < bb_lower:
                score += 2
                detail["bollinger"] = 2
            elif last_close > bb_upper:
                score -= 2
                detail["bollinger"] = -2

    sma_fast = latest.get("sma_fast")
    sma_slow = latest.get("sma_slow")
    if sma_fast is not None and sma_slow is not None:
        fast_ok = not (isinstance(sma_fast, float) and np.isnan(sma_fast))
        slow_ok = not (isinstance(sma_slow, float) and np.isnan(sma_slow))
        if fast_ok and slow_ok:
            if sma_fast > sma_slow:
                score += 2
                detail["sma_cross"] = 2
            elif sma_fast < sma_slow:
                score -= 2
                detail["sma_cross"] = -2

    volume_sma = latest.get("volume_sma")
    last_volume = float(volume.iloc[-1])
    if volume_sma is not None and not (isinstance(volume_sma, float) and np.isnan(volume_sma)):
        if last_volume > volume_sma * 1.5:
            v = 1 if score > 0 else -1
            score += v
            detail["volume"] = v

    prev_close = float(close.iloc[-2]) if len(close) >= 2 else last_close
    result = _base_result(ticker, last_close, prev_close, rsi)
    result["score"] = score
    result["signal"] = _signal(score, buy_th, sell_th)
    result["detail"] = detail
    return result


def score_candles(ticker, indicators, df, config) -> dict:
    close = df["Close"]
    last_close = float(close.iloc[-1])
    prev_close = float(close.iloc[-2]) if len(close) >= 2 else last_close
    rsi_val = indicators.get("rsi")

    if len(df) < 2:
        result = _base_result(ticker, last_close, prev_close, rsi_val)
        result["score"] = 0
        result["signal"] = "hold"
        result["detail"] = {}
        return result

    ohlc = df[["Open", "High", "Low", "Close"]]
    curr = ohlc.iloc[-1]
    prev = ohlc.iloc[-2]

    body_curr = curr["Close"] - curr["Open"]
    body_prev = prev["Close"] - prev["Open"]
    range_curr = curr["High"] - curr["Low"]
    upper_wick_curr = curr["High"] - max(curr["Open"], curr["Close"])
    lower_wick_curr = min(curr["Open"], curr["Close"]) - curr["Low"]

    score = 0
    detail = {}

    if body_prev < 0 and body_curr > 0 and curr["Open"] < prev["Close"] and curr["Close"] > prev["Open"]:
        score += 2
        detail["engulfing"] = 2
    elif body_prev > 0 and body_curr < 0 and curr["Open"] > prev["Close"] and curr["Close"] < prev["Open"]:
        score -= 2
        detail["engulfing"] = -2

    if abs(body_curr) > 0 and lower_wick_curr >= 2 * abs(body_curr) and upper_wick_curr <= abs(body_curr) * 0.3:
        v = 2 if body_curr < 0 else 1
        score += v
        detail["hammer"] = v

    if abs(body_curr) > 0 and upper_wick_curr >= 2 * abs(body_curr) and lower_wick_curr <= abs(body_curr) * 0.3:
        v = -2 if body_curr > 0 else -1
        score += v
        detail["shooting_star"] = v

    if range_curr > 0 and abs(body_curr) / range_curr <= 0.1:
        if isinstance(rsi_val, pd.Series):
            rsi_last = rsi_val.iloc[-1]
        else:
            rsi_last = rsi_val
        if rsi_last is not None and not np.isnan(rsi_last):
            if rsi_last > 70:
                score -= 1
                detail["doji"] = -1
            elif rsi_last < 30:
                score += 1
                detail["doji"] = 1

    result = _base_result(ticker, last_close, prev_close, rsi_val)
    result["score"] = score
    result["signal"] = _signal(score, 2, -2)
    result["detail"] = detail
    return result


def score_gradient(ticker, indicators, df, config) -> dict:
    close = df["Close"]
    volume = df["Volume"]
    latest = {k: v.iloc[-1] if isinstance(v, pd.Series) else v for k, v in indicators.items()}
    last_close = float(close.iloc[-1])
    prev_close = float(close.iloc[-2]) if len(close) >= 2 else last_close
    rsi_val = latest.get("rsi")
    score = 0.0
    detail = {}

    rsi = latest.get("rsi")
    if rsi is not None and not (isinstance(rsi, float) and np.isnan(rsi)):
        if rsi < 30 and rsi > 0:
            v = round(3 * (1 - rsi / 30), 2)
            score += v
            detail["rsi"] = v
        elif rsi > 70 and rsi < 100:
            v = round(-3 * ((rsi - 70) / 30), 2)
            score += v
            detail["rsi"] = v

    macd_hist = indicators.get("macd_hist")
    if macd_hist is not None and len(macd_hist) >= 5:
        curr = macd_hist.iloc[-1]
        if not pd.isna(curr):
            hist_std = macd_hist.tail(20).std()
            if hist_std > 0:
                v = round(min(2, max(-2, curr / hist_std * 1.5)), 2)
                score += v
                detail["macd"] = v

    bb_lower, bb_upper = latest.get("bb_lower"), latest.get("bb_upper")
    if bb_lower is not None and bb_upper is not None:
        lower_ok = not (isinstance(bb_lower, float) and np.isnan(bb_lower))
        upper_ok = not (isinstance(bb_upper, float) and np.isnan(bb_upper))
        if lower_ok and upper_ok and bb_upper > bb_lower:
            percent_b = (last_close - bb_lower) / (bb_upper - bb_lower)
            if percent_b < 0:
                v = round(min(2, -percent_b * 2), 2)
                score += v
                detail["bollinger"] = v
            elif percent_b > 1:
                v = round(-min(2, (percent_b - 1) * 2), 2)
                score += v
                detail["bollinger"] = v

    sma_series = indicators.get("sma_fast")
    if isinstance(sma_series, pd.Series) and len(sma_series) >= 5:
        slope = (sma_series.iloc[-1] - sma_series.iloc[-5]) / sma_series.iloc[-5]
        v = round(min(2, max(-2, slope * 100)), 2)
        score += v
        detail["sma_slope"] = v

    result = _base_result(ticker, last_close, prev_close, rsi_val)
    result["score"] = round(score, 1)
    result["signal"] = _signal(score, 3, -3)
    result["detail"] = detail
    return result


def score_composite(ticker, indicators, df, config) -> dict:
    methods = {
        "Vote": score_weighted_vote,
        "Candle": score_candles,
        "Gradient": score_gradient,
    }

    raw = {}
    for name, fn in methods.items():
        r = fn(ticker, indicators, df, config)
        raw[name] = r["score"]

    scoring_config = config.get("scoring", {})
    buy_th = scoring_config.get("strong_buy_threshold", 5)
    sell_th = scoring_config.get("strong_sell_threshold", -5)

    avg = sum(raw.values()) / len(raw)

    close = df["Close"]
    last_close = float(close.iloc[-1])
    prev_close = float(close.iloc[-2]) if len(close) >= 2 else last_close
    rsi_val = indicators.get("rsi")

    base = _base_result(ticker, last_close, prev_close, rsi_val)
    base["score"] = round(avg, 1)
    base["signal"] = _signal(avg, buy_th, sell_th)
    base["methods"] = raw
    return base
