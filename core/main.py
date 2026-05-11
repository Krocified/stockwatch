from core.analyzer import compute_all
from core.config import Config
from core.database import log_alert, was_notified_recently
from core.fetcher import fetch_data
from core.market import is_market_hours
from core.notifier import notify_summary
from core.scorer import score_ticker


def _score_single(ticker: str, df, config: dict) -> dict:
    indicators = compute_all(df, config)
    return score_ticker(ticker, indicators, df, config)


def main() -> None:
    config = Config()
    results = []
    cooldown = config.notifications.get("cooldown_hours", 24)
    mtf = config._data.get("multi_timeframe", {})
    mtf_enabled = mtf.get("enabled", False)

    mh = config._data.get("market_hours", {})
    if mh.get("enabled", False):
        if not is_market_hours(
            mh.get("timezone", "Asia/Jakarta"),
            mh.get("open_time", "09:00"),
            mh.get("close_time", "16:00"),
        ):
            print("Outside market hours — skipping")
            return

    for ticker in config.watchlist:
        try:
            daily_df = fetch_data(ticker, period="1y")
            daily_result = _score_single(ticker, daily_df, config._data)

            if mtf_enabled:
                try:
                    hourly_period = mtf.get("hourly_period", "1mo")
                    hourly_weight = mtf.get("hourly_weight", 0.5)
                    hourly_df = fetch_data(ticker, period=hourly_period, interval="1h")
                    hourly_result = _score_single(ticker, hourly_df, config._data)

                    combined = round(daily_result["score"] + hourly_result["score"] * hourly_weight)
                    thr = config._data.get("scoring", {})
                    buy_th = thr.get("strong_buy_threshold", 5)
                    sell_th = thr.get("strong_sell_threshold", -5)

                    daily_result["score"] = combined
                    daily_result["signal"] = (
                        "buy" if combined >= buy_th else "sell" if combined <= sell_th else "hold"
                    )
                except Exception as e:
                    print(f"  ⚠️  {ticker}: hourly data skipped ({e})")

            result = daily_result

            if result["signal"] in ("buy", "sell"):
                if not was_notified_recently(ticker, cooldown):
                    result["_should_notify"] = True
                    log_alert(ticker, result["signal"], result["score"])
                    print(f"🔔 {ticker}: {result['signal'].upper()} ({result['score']:+d}) — notified")
                else:
                    result["_should_notify"] = False
                    print(f"⏳ {ticker}: {result['signal'].upper()} ({result['score']:+d}) — cooldown")
            else:
                result["_should_notify"] = False
                print(f"  {ticker}: HOLD ({result['score']:+d})")

            results.append(result)
        except Exception as e:
            print(f"⚠️  {ticker}: ERROR — {e}")

    notify_summary(results, config._data)

    actionable = [r for r in results if r.get("_should_notify")]
    print(f"\nDone. {len(actionable)} notification(s) sent.")


if __name__ == "__main__":
    main()
