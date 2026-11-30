from datetime import datetime, timedelta, timezone
from core.scheduler import AnalysisScheduler


class _FakeConfig:
    def __init__(self, interval_minutes=60, mh_enabled=False):
        self.raw = {
            "schedule": {"interval_minutes": interval_minutes},
            "market_hours": {
                "enabled": mh_enabled,
                "timezone": "Asia/Jakarta",
                "open_time": "09:00",
                "close_time": "16:00",
            },
        }


def test_scheduler_waits_one_interval_before_first_run():
    t = [datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)]
    runs = []
    sched = AnalysisScheduler(_FakeConfig(interval_minutes=60), run_fn=lambda cfg: runs.append(t[0]), now_fn=lambda: t[0])

    assert sched.tick() is False
    t[0] += timedelta(minutes=59)
    assert sched.tick() is False
    t[0] += timedelta(minutes=1)
    assert sched.tick() is True
    assert len(runs) == 1


def test_heartbeat_keeps_health_fresh_while_market_closed():
    from core.health import HealthState

    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
    later = t0 + timedelta(hours=12)
    health = HealthState(started_at=t0)
    sched = AnalysisScheduler(
        _FakeConfig(interval_minutes=60, mh_enabled=True),
        run_fn=lambda cfg: None,
        now_fn=lambda: later,
        market_open_fn=lambda tz, o, c: False,
        health=health,
    )

    assert sched.tick() is False
    assert health.evaluate(later, 60)["ok"] is True


def test_daily_interval_with_market_hours_runs_when_window_opens():
    t = [datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)]
    market_open = [False]
    runs = []
    sched = AnalysisScheduler(
        _FakeConfig(interval_minutes=1440, mh_enabled=True),
        run_fn=lambda cfg: runs.append(t[0]),
        now_fn=lambda: t[0],
        market_open_fn=lambda tz, o, c: market_open[0],
    )

    # 24h elapsed, but market closed -> waits
    t[0] += timedelta(minutes=1440)
    assert sched.tick() is False
    assert runs == []

    # 5 minutes later market opens -> runs immediately on that 5-min tick
    t[0] += timedelta(minutes=5)
    market_open[0] = True
    assert sched.tick() is True
    assert len(runs) == 1
