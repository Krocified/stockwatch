from datetime import datetime, timedelta, timezone
from typing import Callable

from core.health import get_health_state
from core.main import RunAlreadyInProgressError, run_analysis
from core.market import is_market_hours

WAKE_MINUTES = 5


class AnalysisScheduler:
    def __init__(
        self,
        config,
        *,
        run_fn: Callable = run_analysis,
        now_fn: Callable[[], datetime] | None = None,
        market_open_fn: Callable = is_market_hours,
        health=None,
    ):
        self.config = config
        self.run_fn = run_fn
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.market_open_fn = market_open_fn
        self.health = health or get_health_state()
        self.started_at = self.now_fn()
        self.last_run_at: datetime | None = None
        self._scheduler = None

    def should_run(self, now: datetime | None = None) -> bool:
        current = now or self.now_fn()
        reference = self.last_run_at or self.started_at
        interval = timedelta(minutes=self.config.raw["schedule"]["interval_minutes"])
        if current - reference < interval:
            return False

        mh = self.config.raw["market_hours"]
        if mh["enabled"] and not self.market_open_fn(mh["timezone"], mh["open_time"], mh["close_time"]):
            return False

        return True

    def tick(self) -> bool:
        now = self.now_fn()
        self.health.last_heartbeat = now
        if not self.should_run(now):
            return False

        self.last_run_at = now
        try:
            self.run_fn(self.config)
        except RunAlreadyInProgressError:
            pass
        return True

    def start(self) -> None:
        from apscheduler.schedulers.background import BackgroundScheduler

        self._scheduler = BackgroundScheduler()
        self._scheduler.add_job(
            self.tick,
            "interval",
            minutes=WAKE_MINUTES,
            coalesce=True,
            max_instances=1,
        )
        self._scheduler.start()

    def shutdown(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
