from datetime import datetime, timedelta, timezone
from typing import Iterable


class CooldownStore:
    def __init__(self, cooldown_hours: float = 24):
        self.cooldown_hours = cooldown_hours
        self._last_alert: dict[str, datetime] = {}

    def is_cooling(self, ticker: str, now: datetime | None = None) -> bool:
        last = self._last_alert.get(ticker)
        if last is None:
            return False
        current = now or datetime.now(timezone.utc)
        return current < last + timedelta(hours=self.cooldown_hours)

    def commit(self, tickers: Iterable[str], now: datetime | None = None) -> None:
        current = now or datetime.now(timezone.utc)
        for ticker in tickers:
            self._last_alert[ticker] = current

    def clear(self) -> None:
        self._last_alert.clear()


_singleton: CooldownStore | None = None


def get_cooldown_store(cooldown_hours: float = 24) -> CooldownStore:
    global _singleton
    if _singleton is None:
        _singleton = CooldownStore(cooldown_hours=cooldown_hours)
    else:
        _singleton.cooldown_hours = cooldown_hours
    return _singleton
