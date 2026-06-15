from core.analyzer import compute_all
from core.config import Config
from core.database import log_alert, was_notified_recently
from core.fetcher import fetch_data
from core.market import is_market_hours
from core.notifier import notify_summary
from core.scorer import score_composite


def _score_single(ticker: str, df, config: dict) -> dict:
    indicators = compute_all(df, config)
    return score_composite(ticker, indicators, df, config)


def main() -> None:
    config = Config()
    results = []
    cfg = config.raw
    cooldown = cfg["notifications"]["cooldown_hours"]
    mtf = cfg["multi_timeframe"]
    mtf_enabled = mtf["enabled"]

    mh = cfg["market_hours"]
    if mh["enabled"]:
        if not is_market_hours(mh["timezone"], mh["open_time"], mh["close_time"]):
            print("Outside market hours — skipping")
            return

    for ticker in config.watchlist:
        try:
            daily_df = fetch_data(ticker, period="1y")
            daily_result = _score_single(ticker, daily_df, cfg)

            if mtf_enabled:
                try:
                    hourly_df = fetch_data(ticker, period=mtf["hourly_period"], interval="1h")
                    hourly_result = _score_single(ticker, hourly_df, cfg)

                    combined = round(daily_result["score"] + hourly_result["score"] * mtf["hourly_weight"])
                    thr = cfg["scoring"]
                    buy_th = thr["strong_buy_threshold"]
                    sell_th = thr["strong_sell_threshold"]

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
                    print(f"🔔 {ticker}: {result['signal'].upper()} ({result['score']:+.1f}) — notified")
                else:
                    result["_should_notify"] = False
                    print(f"⏳ {ticker}: {result['signal'].upper()} ({result['score']:+.1f}) — cooldown")
            else:
                result["_should_notify"] = False
                print(f"  {ticker}: HOLD ({result['score']:+.1f})")

            results.append(result)
        except Exception as e:
            print(f"⚠️  {ticker}: ERROR — {e}")

    notify_summary(results, cfg)

    actionable = [r for r in results if r.get("_should_notify")]
    print(f"\nDone. {len(actionable)} notification(s) sent.")


if __name__ == "__main__":
    main()
