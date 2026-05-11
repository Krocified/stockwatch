from core.analyzer import compute_all
from core.config import Config
from core.database import log_alert, was_notified_recently
from core.fetcher import fetch_data
from core.notifier import notify_summary
from core.scorer import score_ticker


def main() -> None:
    config = Config()
    results = []
    cooldown = config.notifications.get("cooldown_hours", 24)

    for ticker in config.watchlist:
        try:
            df = fetch_data(ticker, period="1y")
            indicators = compute_all(df, config._data)
            result = score_ticker(ticker, indicators, df, config._data)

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
