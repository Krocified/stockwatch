from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from core.health import HealthState
from core.main import RunAlreadyInProgressError
from web.app import create_app


class _AppConfig:
    def __init__(self, run_token="secret-123", interval=60):
        self.watchlist = ["NVDA"]
        self.raw = {
            "schedule": {"interval_minutes": interval},
            "market_hours": {"enabled": False, "timezone": "Asia/Jakarta", "open_time": "09:00", "close_time": "16:00"},
            "run_token": run_token,
        }


def test_health_endpoint_returns_200_when_healthy_and_503_when_degraded():
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    health = HealthState(started_at=t0)
    app = create_app(config=_AppConfig(), health=health, start_scheduler=False)
    client = TestClient(app)

    r = client.get("/health")
    assert r.status_code == 200

    health.last_email_ok = False
    r2 = client.get("/health")
    assert r2.status_code == 503


def test_run_endpoint_enforces_token_and_handles_409():
    health = HealthState(started_at=datetime.now(timezone.utc))
    app = create_app(
        config=_AppConfig(run_token="secret-123"),
        health=health,
        run_fn=lambda cfg: {"status": "completed", "notified": ["NVDA"]},
        start_scheduler=False,
    )
    client = TestClient(app)

    assert client.post("/run").status_code == 401
    assert client.post("/run", headers={"X-Run-Token": "wrong"}).status_code == 401

    ok = client.post("/run", headers={"X-Run-Token": "secret-123"})
    assert ok.status_code == 200
    assert ok.json()["notified"] == ["NVDA"]

    busy_app = create_app(
        config=_AppConfig(run_token="secret-123"),
        health=health,
        run_fn=lambda cfg: (_ for _ in ()).throw(RunAlreadyInProgressError("busy")),
        start_scheduler=False,
    )
    busy_client = TestClient(busy_app)
    assert busy_client.post("/run", headers={"X-Run-Token": "secret-123"}).status_code == 409


def test_index_returns_status_overview():
    health = HealthState(started_at=datetime.now(timezone.utc))
    app = create_app(config=_AppConfig(), health=health, start_scheduler=False)
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    assert "StockWatch" in r.text
