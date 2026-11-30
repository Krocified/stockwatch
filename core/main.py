import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from core.analyzer import compute_all
from core.config import Config
from core.cooldown import CooldownStore, get_cooldown_store
from core.fetcher import fetch_data
from core.health import HealthState, get_health_state
from core.market import is_market_hours
from core.notifier import notify_summary, send_failure_alert
from core.scorer import score_composite

logger = logging.getLogger(__name__)

_RUN_LOCK = threading.Lock()


class RunAlreadyInProgressError(RuntimeError):
    pass


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _score_single(ticker: str, df, config: dict) -> dict:
    indicators = compute_all(df, config)
    return score_composite(ticker, indicators, df, config)


def _record_failure_run(health: HealthState) -> None:
    health.last_run_ok = False
    health.consecutive_fetch_failures += 1


def _maybe_failure_alert(cfg: dict, health: HealthState, now: datetime, message: str) -> None:
    if health.consecutive_fetch_failures < 3:
        return
    last = health.last_failure_alert_at
    if last is not None and now - last < timedelta(hours=24):
        return
    try:
        if send_failure_alert(message, cfg):
            health.last_failure_alert_at = now
    except Exception as e:
        logger.error("failure alert send failed: %s", e)


def _execute_run(
    config,
    cfg: dict,
    cooldown: CooldownStore,
    health: HealthState,
    now_fn: Callable[[], datetime],
    deadline: float,
) -> dict:
    now = now_fn()

    mh = cfg["market_hours"]
    if mh["enabled"] and not is_market_hours(mh["timezone"], mh["open_time"], mh["close_time"]):
        health.last_run_ok = True
        return {"status": "skipped", "reason": "outside market hours", "results": [], "notified": [], "email_ok": None}

    results: list[dict] = []
    pending: list[str] = []
    failures: list[str] = []
    mtf = cfg["multi_timeframe"]
    thr = cfg["scoring"]
    timed_out = False

    for ticker in config.watchlist:
        if time.monotonic() >= deadline:
            timed_out = True
            break
        try:
            daily_df = fetch_data(ticker, period="1y")
            daily_result = _score_single(ticker, daily_df, cfg)

            if mtf["enabled"]:
                try:
                    hourly_df = fetch_data(ticker, period=mtf["hourly_period"], interval="1h")
                    hourly_result = _score_single(ticker, hourly_df, cfg)
                    combined = round(daily_result["score"] + hourly_result["score"] * mtf["hourly_weight"])
                    daily_result["score"] = combined
                    daily_result["signal"] = (
                        "buy"
                        if combined >= thr["strong_buy_threshold"]
                        else "sell"
                        if combined <= thr["strong_sell_threshold"]
                        else "hold"
                    )
                except Exception as e:
                    logger.warning("%s: hourly data skipped (%s)", ticker, e)

            result = daily_result
            result["_should_notify"] = False
            if result["signal"] in ("buy", "sell") and not cooldown.is_cooling(ticker, now=now):
                result["_should_notify"] = True
                pending.append(ticker)

            results.append(result)
        except Exception as e:
            failures.append(ticker)
            logger.warning("%s: ERROR — %s", ticker, e)

    if timed_out:
        logger.error("run exceeded deadline; skipping email and cooldown commit")
        _record_failure_run(health)
        health.last_results = results
        _maybe_failure_alert(cfg, health, now, "StockWatch run timed out before completing.")
        return {
            "status": "timeout",
            "results": results,
            "notified": [],
            "email_ok": None,
            "failed_tickers": failures,
        }

    all_failed = bool(config.watchlist) and len(failures) == len(config.watchlist)
    health.last_run_ok = not all_failed
    if all_failed:
        health.consecutive_fetch_failures += 1
    else:
        health.consecutive_fetch_failures = 0

    email_ok: bool | None = None
    if pending and time.monotonic() < deadline:
        try:
            sent = notify_summary(results, cfg)
            if sent:
                cooldown.commit(pending, now=now)
                email_ok = True
            else:
                email_ok = None
        except Exception as e:
            email_ok = False
            logger.error("email send failed: %s", e)
    health.last_email_ok = email_ok
    health.last_results = results

    if all_failed:
        message = (
            f"{len(failures)}/{len(config.watchlist)} tickers failed to fetch "
            f"for {health.consecutive_fetch_failures} consecutive runs."
        )
        _maybe_failure_alert(cfg, health, now, message)

    return {
        "status": "completed",
        "results": results,
        "notified": pending,
        "email_ok": email_ok,
        "failed_tickers": failures,
    }


def run_analysis(
    config=None,
    *,
    cooldown: CooldownStore | None = None,
    health: HealthState | None = None,
    now_fn: Callable[[], datetime] = _now_utc,
    timeout_seconds: float = 600.0,
) -> dict:
    config = config or Config()
    cfg = config.raw
    cooldown = cooldown or get_cooldown_store(cfg["notifications"]["cooldown_hours"])
    health = health or get_health_state()

    if not _RUN_LOCK.acquire(blocking=False):
        raise RunAlreadyInProgressError("Analysis run already in progress")

    try:
        health.last_run_started = now_fn()
        deadline = time.monotonic() + timeout_seconds
        summary = _execute_run(config, cfg, cooldown, health, now_fn, deadline)
        health.last_run_finished = now_fn()
        return summary
    finally:
        _RUN_LOCK.release()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    summary = run_analysis()
    print(f"Status: {summary['status']}")
    for r in summary["results"]:
        print(f"{r['ticker']:10s} {r['signal'].upper():5s} {r['score']:+.1f}")
    print(f"Notified: {len(summary['notified'])}")


if __name__ == "__main__":
    main()
