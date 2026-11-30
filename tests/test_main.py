from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest

from core.cooldown import CooldownStore
from core.health import HealthState
from core.main import RunAlreadyInProgressError, _RUN_LOCK, run_analysis


def _fake_df(close_values):
    n = len(close_values)
    return pd.DataFrame(
        {
            "Open": close_values,
            "High": [c + 1 for c in close_values],
            "Low": [c - 1 for c in close_values],
            "Close": close_values,
            "Volume": [1000] * n,
        }
    )


def _StubConfig(watchlist=("NVDA",), email_enabled=True, market_hours_enabled=False):
    class C:
        def __init__(self):
            self.watchlist = list(watchlist)
            self.raw = {
                "watchlist": list(watchlist),
                "analysis": {},
                "scoring": {"strong_buy_threshold": 3, "strong_sell_threshold": -3},
                "schedule": {"interval_minutes": 60},
                "notifications": {"cooldown_hours": 24},
                "market_hours": {
                    "enabled": market_hours_enabled,
                    "timezone": "Asia/Jakarta",
                    "open_time": "09:00",
                    "close_time": "16:00",
                },
                "multi_timeframe": {"enabled": False, "hourly_period": "1mo", "hourly_weight": 0.5},
                "gmail": {
                    "enabled": email_enabled,
                    "client_id": "cid",
                    "client_secret": "csec",
                    "refresh_token": "rtok",
                    "from_addr": "me@gmail.com",
                    "to_addr": "me@gmail.com",
                },
                "run_token": "tok",
            }

    return C()


def test_run_commits_cooldown_only_after_successful_email(monkeypatch):
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    store = CooldownStore(cooldown_hours=24)
    health = HealthState(started_at=t0)

    monkeypatch.setattr("core.main.fetch_data", lambda *a, **kw: _fake_df([100.0] * 30))
    monkeypatch.setattr(
        "core.main._score_single",
        lambda ticker, df, cfg: {
            "ticker": ticker,
            "score": 4.0,
            "signal": "buy",
            "latest_close": 100.0,
            "change_pct": 1.0,
            "direction": "▲",
            "latest_rsi": 25.0,
            "methods": {"Vote": 4.0, "Candle": 4.0, "Gradient": 4.0},
        },
    )

    def fail_notify(results, cfg):
        raise RuntimeError("gmail 500")

    monkeypatch.setattr("core.main.notify_summary", fail_notify)

    summary = run_analysis(_StubConfig(), cooldown=store, health=health, now_fn=lambda: t0)
    assert summary["email_ok"] is False
    assert store.is_cooling("NVDA", now=t0) is False
    assert health.evaluate(t0, 60)["ok"] is False

    # Next run succeeds -> cooldown commits and health recovers
    monkeypatch.setattr("core.main.notify_summary", lambda results, cfg: True)
    summary2 = run_analysis(_StubConfig(), cooldown=store, health=health, now_fn=lambda: t0)
    assert summary2["email_ok"] is True
    assert store.is_cooling("NVDA", now=t0) is True
    assert health.evaluate(t0, 60)["ok"] is True


def test_three_consecutive_all_ticker_failures_send_one_failure_alert(monkeypatch):
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    store = CooldownStore(cooldown_hours=24)
    health = HealthState(started_at=t0)
    alerts = []

    def fail_fetch(*a, **kw):
        raise RuntimeError("yahoo 429")

    monkeypatch.setattr("core.main.fetch_data", fail_fetch)
    monkeypatch.setattr("core.main.send_failure_alert", lambda msg, cfg: alerts.append(msg) or True)

    for i in range(4):
        run_analysis(
            _StubConfig(watchlist=("NVDA", "GOOGL")),
            cooldown=store,
            health=health,
            now_fn=lambda: t0 + timedelta(hours=i),
        )

    assert len(alerts) == 1
    assert health.consecutive_fetch_failures == 4


def test_timeout_skips_email_and_cooldown(monkeypatch):
    import time as _time

    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    store = CooldownStore(cooldown_hours=24)
    health = HealthState(started_at=t0)
    sent = []

    def slow_fetch(*a, **kw):
        _time.sleep(0.02)
        return _fake_df([100.0] * 30)

    monkeypatch.setattr("core.main.fetch_data", slow_fetch)
    monkeypatch.setattr(
        "core.main._score_single",
        lambda ticker, df, cfg: {
            "ticker": ticker,
            "score": 4.0,
            "signal": "buy",
            "latest_close": 100.0,
            "change_pct": 1.0,
            "direction": "▲",
            "latest_rsi": 25.0,
            "methods": {"Vote": 4.0, "Candle": 4.0, "Gradient": 4.0},
        },
    )
    monkeypatch.setattr("core.main.notify_summary", lambda results, cfg: sent.append(1) or True)
    monkeypatch.setattr("core.main.send_failure_alert", lambda msg, cfg: False)

    summary = run_analysis(
        _StubConfig(watchlist=("NVDA", "GOOGL")),
        cooldown=store,
        health=health,
        now_fn=lambda: t0,
        timeout_seconds=0.01,
    )

    assert summary["status"] == "timeout"
    assert sent == []
    assert store.is_cooling("NVDA", now=t0) is False
    assert health.last_run_ok is False
    assert health.consecutive_fetch_failures == 1


def test_concurrent_run_raises_already_in_progress():
    assert _RUN_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(RunAlreadyInProgressError):
            run_analysis(_StubConfig())
    finally:
        _RUN_LOCK.release()


def test_health_staleness_window():
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    h = HealthState(started_at=t0)
    # Within startup grace window (2*60 + 30 = 150 min) -> ok
    assert h.evaluate(t0 + timedelta(minutes=149), 60)["ok"] is True
    # Past grace window with no completed run -> 503
    assert h.evaluate(t0 + timedelta(minutes=151), 60)["ok"] is False
