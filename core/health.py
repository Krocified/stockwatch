from datetime import datetime, timedelta, timezone


class HealthState:
    def __init__(self, started_at: datetime):
        self.started_at = started_at
        self.last_run_started: datetime | None = None
        self.last_run_finished: datetime | None = None
        self.last_run_ok: bool | None = None
        self.last_email_ok: bool | None = None
        self.consecutive_fetch_failures: int = 0
        self.last_failure_alert_at: datetime | None = None
        self.last_heartbeat: datetime | None = None
        self.last_results: list[dict] = []

    def evaluate(self, now: datetime, interval_minutes: int) -> dict:
        max_age = timedelta(minutes=2 * interval_minutes + 30)
        reference = self.last_heartbeat or self.last_run_finished or self.started_at
        stale = (now - reference) > max_age

        if stale:
            reason = "stale"
        elif self.last_run_ok is False:
            reason = "last run failed"
        elif self.last_email_ok is False:
            reason = "last email send failed"
        else:
            reason = "ok"

        return {
            "ok": reason == "ok",
            "reason": reason,
            "last_run_finished": self.last_run_finished.isoformat() if self.last_run_finished else None,
            "consecutive_fetch_failures": self.consecutive_fetch_failures,
        }


_singleton: HealthState | None = None


def get_health_state() -> HealthState:
    global _singleton
    if _singleton is None:
        _singleton = HealthState(started_at=datetime.now(timezone.utc))
    return _singleton
