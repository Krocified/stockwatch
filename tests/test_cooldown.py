from datetime import datetime, timedelta, timezone
from core.cooldown import CooldownStore


def test_unseen_ticker_is_not_cooling():
    store = CooldownStore(cooldown_hours=24)
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    assert store.is_cooling("BBCA.JK", now=now) is False


def test_committed_ticker_cools_until_window_expires():
    store = CooldownStore(cooldown_hours=24)
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    store.commit(["BBCA.JK", "NVDA"], now=t0)

    assert store.is_cooling("BBCA.JK", now=t0 + timedelta(hours=23, minutes=59)) is True
    assert store.is_cooling("BBCA.JK", now=t0 + timedelta(hours=24, seconds=1)) is False
    assert store.is_cooling("GOOGL", now=t0) is False
