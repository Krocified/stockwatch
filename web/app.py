import hmac
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Callable

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse

from core.config import Config
from core.health import HealthState, get_health_state
from core.main import RunAlreadyInProgressError, run_analysis
from core.scheduler import AnalysisScheduler


def create_app(
    *,
    config: Config | None = None,
    health: HealthState | None = None,
    run_fn: Callable = run_analysis,
    start_scheduler: bool = True,
) -> FastAPI:
    cfg = config or Config()
    state = health or get_health_state()
    scheduler: AnalysisScheduler | None = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal scheduler
        if start_scheduler:
            scheduler = AnalysisScheduler(cfg, health=state)
            scheduler.start()
        yield
        if scheduler is not None:
            scheduler.shutdown()

    app = FastAPI(lifespan=lifespan)

    @app.get("/health")
    def health_endpoint():
        interval = cfg.raw["schedule"]["interval_minutes"]
        result = state.evaluate(datetime.now(timezone.utc), interval)
        return JSONResponse(status_code=200 if result["ok"] else 503, content=result)

    @app.post("/run")
    def run_endpoint(x_run_token: str | None = Header(default=None)):
        expected = cfg.raw.get("run_token", "")
        if not expected or not x_run_token or not hmac.compare_digest(x_run_token, expected):
            raise HTTPException(status_code=401, detail="invalid run token")
        try:
            return run_fn(cfg)
        except RunAlreadyInProgressError:
            raise HTTPException(status_code=409, detail="run already in progress")

    @app.get("/", response_class=PlainTextResponse)
    def index():
        lines = ["StockWatch", f"Status: {'ok' if state.last_run_ok is not False else 'degraded'}"]
        lines.append(
            f"Last run: {state.last_run_finished.isoformat() if state.last_run_finished else 'never'}"
        )
        if state.last_results:
            lines.append("")
            for r in state.last_results:
                lines.append(
                    f"{r.get('ticker', '?'):10s} {str(r.get('signal', '?')).upper():5s} {r.get('score', 0):+.1f}"
                )
        return "\n".join(lines)

    return app


app = create_app(start_scheduler=os.getenv("STOCKWATCH_DISABLE_SCHEDULER") != "1")
