# StockWatch Cloud Revamp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move StockWatch from a local systemd CLI to a free Render web service that keeps itself alive via UptimeRobot, runs technical analysis on a configurable interval, tracks cooldowns in memory, and sends email alerts via the Gmail API.

**Architecture:** A single-worker FastAPI web service (`web/app.py`) hosts `GET /health`, `POST /run`, and `GET /`. On startup it launches an internal `AnalysisScheduler` (`core/scheduler.py`) that wakes every 5 minutes and triggers `run_analysis()` (`core/main.py`) when the configured interval has elapsed and market-hours rules allow. Cooldowns and health state live in-process (`core/cooldown.py`, `core/health.py`); outbound alerts go through the Gmail REST API over HTTPS (`core/gmail.py`).

**Tech Stack:** Python 3.10+, FastAPI, Uvicorn, APScheduler, `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `yfinance`, `pandas`, `numpy`, `pyyaml`, `python-dotenv`, `pytest`, `httpx`.

**Spec:** `docs/superpowers/specs/2026-11-30-stockwatch-cloud-revamp-design.md`

## Global Constraints

- Python `>=3.10`.
- Render free web service ($0/month), single uvicorn worker (so in-memory cooldown, health state, and scheduler are not duplicated).
- No outbound SMTP (`smtplib`), no desktop notifications (`notify-send`, `gi`), no SQLite (`core/database.py`, `alerts.db`), no systemd files (`stockwatch.timer`, `install.sh`).
- Outbound email via Gmail API (`users.messages.send`) over HTTPS using `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `STOCKWATCH_EMAIL_FROM`, `STOCKWATCH_EMAIL_TO`.
- Cooldown committed only after a successful email send.
- `yfinance` calls use a 30s timeout and 2 retries with exponential backoff; whole run has a 10-minute deadline.
- 3 consecutive all-ticker fetch failures send one failure email (24h cooldown).
- `GET /health` returns 200 when healthy, 503 when last completed run is older than `2 * interval + 30 min`, last run failed, or last email send failed.
- `POST /run` requires header `X-Run-Token` matching `STOCKWATCH_RUN_TOKEN`, shares a single-flight lock with the scheduler, and returns 409 if a run is in progress.

## Review Focus

- Gmail send fails mid-run → cooldown is not committed, `health.last_email_ok` becomes `False`, `/health` returns 503, and the next run retries the same ticker.
- 3 consecutive runs where every ticker fails to fetch → sends one failure alert email, and a 4th consecutive failure within 24h does not send a duplicate failure email.
- Concurrent `POST /run` while a scheduled or manual run holds the single-flight lock → returns HTTP 409 immediately without running analysis twice.
- `STOCKWATCH_INTERVAL_MINUTES=1440` with market-hours filter enabled → 5-minute scheduler tick still catches the market window once per day instead of skipping the day.
- Freshly started service before its first scheduled run completes → `/health` returns 200 during the initial grace window (`2 * interval + 30 min` from startup) and 503 once that grace window expires without a completed run.

---

## File Map

- Create: `requirements-dev.txt` — test dependencies (`pytest`, `httpx`)
- Modify: `requirements.txt`, `pyproject.toml` — runtime dependencies
- Create: `core/cooldown.py` — in-memory `CooldownStore`
- Delete: `core/database.py`, `test_email.py`, `install.sh`, `stockwatch.timer`
- Modify: `core/config.py`, `.env.example` — Gmail API, interval, and run-token config
- Modify: `core/fetcher.py` — 30s timeout + 2 retries with backoff
- Create: `core/gmail.py` — Gmail API MIME builder and sender
- Create: `scripts/gmail_auth.py` — one-time local OAuth refresh-token helper
- Modify: `core/notifier.py` — summary formatter + Gmail dispatch (drop desktop & SMTP)
- Create: `core/health.py` — `HealthState` tracking staleness, run failure, email failure, and consecutive fetch failures
- Modify: `core/main.py` — `run_analysis()` with single-flight lock, 10-min deadline, commit-after-send cooldown, and 3-strike failure email
- Create: `core/scheduler.py` — `AnalysisScheduler` (5-min wake, interval + market-hours check)
- Create: `web/app.py` — FastAPI app (`/health`, `/run`, `/`)
- Create: `render.yaml` — Render free web service Blueprint
- Modify: `README.md`, `docs/CLAUDE.md` — cloud deployment & architecture docs
- Tests: `tests/test_cooldown.py`, `tests/test_config.py`, `tests/test_fetcher.py`, `tests/test_gmail.py`, `tests/test_notifier.py`, `tests/test_main.py`, `tests/test_scheduler.py`, `tests/test_app.py`

---

### Task 1: Dependencies & In-Memory Cooldown Store

**Files:**
- Modify: `requirements.txt`
- Modify: `pyproject.toml`
- Create: `requirements-dev.txt`
- Create: `core/cooldown.py`
- Delete: `core/database.py`
- Test: `tests/test_cooldown.py`

**Interfaces:**
- Produces:
  - `core.cooldown.CooldownStore(cooldown_hours: float = 24)`
  - `CooldownStore.is_cooling(ticker: str, now: datetime | None = None) -> bool`
  - `CooldownStore.commit(tickers: Iterable[str], now: datetime | None = None) -> None`
  - `CooldownStore.clear() -> None`
  - `core.cooldown.get_cooldown_store(cooldown_hours: float = 24) -> CooldownStore`

- [ ] **Step 1: Update `requirements.txt`, `pyproject.toml`, and create `requirements-dev.txt`, then install**

`requirements.txt`:
```text
pyyaml>=6.0
python-dotenv>=1.0.0
yfinance>=0.2.0
pandas>=2.0.0
numpy>=1.24.0
fastapi>=0.110.0
uvicorn>=0.29.0
apscheduler>=3.10.0
google-api-python-client>=2.120.0
google-auth>=2.28.0
google-auth-oauthlib>=1.2.0
```

`requirements-dev.txt`:
```text
-r requirements.txt
pytest>=8.0.0
httpx>=0.27.0
```

Update `pyproject.toml` `dependencies` list to match `requirements.txt`.

Run: `pip install -r requirements-dev.txt`
Expected: installs cleanly.

- [ ] **Step 2: Write failing tests in `tests/test_cooldown.py`**

```python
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
```

- [ ] **Step 3: Run pytest to verify failure**

Run: `pytest tests/test_cooldown.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'core.cooldown'`)

- [ ] **Step 4: Implement `core/cooldown.py` and delete `core/database.py`**

Implement `CooldownStore` with a `dict[str, datetime]` storing UTC timestamps and a module-level singleton accessor `get_cooldown_store(cooldown_hours: float = 24) -> CooldownStore` (updates `cooldown_hours` on the singleton when called). Remove `core/database.py`.

- [ ] **Step 5: Run pytest to verify pass**

Run: `pytest tests/test_cooldown.py -v`
Expected: PASS (2 passed)

- [ ] **Step 6: Commit**

```bash
git add requirements.txt requirements-dev.txt pyproject.toml core/cooldown.py tests/test_cooldown.py
git rm -f core/database.py
git commit -m "feat(cooldown): replace sqlite cooldown with in-memory store"
```

---

### Task 2: Configuration Update for Gmail API, Interval, and Run Token

**Files:**
- Modify: `core/config.py`
- Modify: `.env.example`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces on `Config` and `Config.raw`:
  - `config.gmail -> dict` with keys `enabled: bool`, `client_id: str`, `client_secret: str`, `refresh_token: str`, `from_addr: str`, `to_addr: str`
  - `config.schedule -> dict` with key `interval_minutes: int` (`STOCKWATCH_INTERVAL_MINUTES` overrides `config.yaml`, default `60`)
  - `config.run_token -> str` (`STOCKWATCH_RUN_TOKEN`, default `""`)
  - `config.notifications -> dict` with key `cooldown_hours: int` (no `desktop` key)

- [ ] **Step 1: Write failing tests in `tests/test_config.py`**

```python
from core.config import Config


def test_config_reads_gmail_interval_and_token_from_env(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("watchlist:\n  - NVDA\nschedule:\n  interval_minutes: 60\n")

    monkeypatch.setenv("STOCKWATCH_EMAIL_ENABLED", "true")
    monkeypatch.setenv("GMAIL_CLIENT_ID", "cid")
    monkeypatch.setenv("GMAIL_CLIENT_SECRET", "csec")
    monkeypatch.setenv("GMAIL_REFRESH_TOKEN", "rtok")
    monkeypatch.setenv("STOCKWATCH_EMAIL_FROM", "me@gmail.com")
    monkeypatch.setenv("STOCKWATCH_EMAIL_TO", "me@gmail.com")
    monkeypatch.setenv("STOCKWATCH_INTERVAL_MINUTES", "1440")
    monkeypatch.setenv("STOCKWATCH_RUN_TOKEN", "secret-token")

    cfg = Config(path=cfg_file, load_env_file=False)
    raw = cfg.raw

    assert raw["gmail"] == {
        "enabled": True,
        "client_id": "cid",
        "client_secret": "csec",
        "refresh_token": "rtok",
        "from_addr": "me@gmail.com",
        "to_addr": "me@gmail.com",
    }
    assert raw["schedule"]["interval_minutes"] == 1440
    assert raw["run_token"] == "secret-token"
    assert "desktop" not in raw["notifications"]
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_config.py -v`
Expected: FAIL

- [ ] **Step 3: Update `core/config.py` and `.env.example`**

In `core/config.py`:
- Accept `load_env_file: bool = True` in `Config.__init__(self, path: Path = DEFAULT_CONFIG_PATH, load_env_file: bool = True)`.
- Replace `email` property with `gmail` property reading `STOCKWATCH_EMAIL_ENABLED`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `STOCKWATCH_EMAIL_FROM`, `STOCKWATCH_EMAIL_TO` (if `to_addr` empty, default to `from_addr`).
- In `schedule` property, return `{"interval_minutes": int(os.getenv("STOCKWATCH_INTERVAL_MINUTES", str(self._data.get("schedule", {}).get("interval_minutes", 60))))}`.
- Add `run_token` property returning `os.getenv("STOCKWATCH_RUN_TOKEN", "")`.
- Remove `desktop` from `notifications`.
- Expose `gmail`, `schedule`, `run_token` on `raw`.
- Update `.env.example` to document `STOCKWATCH_EMAIL_ENABLED`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `STOCKWATCH_EMAIL_FROM`, `STOCKWATCH_EMAIL_TO`, `STOCKWATCH_INTERVAL_MINUTES`, `STOCKWATCH_RUN_TOKEN`, removing SMTP and desktop variables.

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/config.py .env.example tests/test_config.py
git commit -m "feat(config): add gmail api, interval, and run token settings"
```

---

### Task 3: Fetcher Timeout & Exponential Backoff Retries

**Files:**
- Modify: `core/fetcher.py`
- Test: `tests/test_fetcher.py`

**Interfaces:**
- Produces: `core.fetcher.fetch_data(ticker: str, period: str = "1y", interval: str = "1d", *, timeout: float = 30.0, retries: int = 2, backoff_base: float = 1.0) -> pd.DataFrame`

- [ ] **Step 1: Write failing tests in `tests/test_fetcher.py`**

```python
import pandas as pd
import pytest
from core.fetcher import fetch_data


def test_fetch_data_retries_then_succeeds(monkeypatch):
    calls = []
    sleeps = []

    class FakeTicker:
        def __init__(self, ticker):
            self.ticker = ticker

        def history(self, period, interval, timeout):
            calls.append((period, interval, timeout))
            if len(calls) < 3:
                raise RuntimeError("transient network failure")
            return pd.DataFrame({"Close": [100.0], "Volume": [1000]})

    monkeypatch.setattr("core.fetcher.yf.Ticker", FakeTicker)
    monkeypatch.setattr("core.fetcher.time.sleep", lambda s: sleeps.append(s))

    df = fetch_data("NVDA", retries=2, timeout=30.0, backoff_base=1.0)
    assert not df.empty
    assert len(calls) == 3
    assert calls[0][2] == 30.0
    assert sleeps == [1.0, 2.0]


def test_fetch_data_raises_after_exhausting_retries(monkeypatch):
    class AlwaysFailTicker:
        def __init__(self, ticker):
            pass

        def history(self, period, interval, timeout):
            return pd.DataFrame()

    monkeypatch.setattr("core.fetcher.yf.Ticker", AlwaysFailTicker)
    monkeypatch.setattr("core.fetcher.time.sleep", lambda s: None)

    with pytest.raises(ValueError, match="No data found"):
        fetch_data("BAD", retries=2)
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_fetcher.py -v`
Expected: FAIL

- [ ] **Step 3: Implement retries and timeout in `core/fetcher.py`**

Pass `timeout=timeout` to `stock.history(...)`. On any exception (including empty DataFrame `ValueError`), retry up to `retries` times sleeping `backoff_base * (2 ** attempt)` seconds; re-raise the last exception after exhausting retries.

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_fetcher.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add core/fetcher.py tests/test_fetcher.py
git commit -m "feat(fetcher): add 30s timeout and exponential backoff retries"
```

---

### Task 4: Gmail API Sender & Local OAuth Script

**Files:**
- Create: `core/gmail.py`
- Create: `scripts/gmail_auth.py`
- Delete: `test_email.py`
- Test: `tests/test_gmail.py`

**Interfaces:**
- Produces:
  - `core.gmail.build_raw_message(from_addr: str, to_addr: str, subject: str, body: str) -> str` (base64url-encoded RFC 2822 message)
  - `core.gmail.send_gmail(*, client_id: str, client_secret: str, refresh_token: str, from_addr: str, to_addr: str, subject: str, body: str, service_factory: Callable | None = None) -> None`

- [ ] **Step 1: Write failing tests in `tests/test_gmail.py`**

```python
import base64
from email import message_from_bytes
from core.gmail import build_raw_message, send_gmail


def test_build_raw_message_encodes_headers_and_body():
    raw = build_raw_message("me@gmail.com", "you@gmail.com", "StockWatch — 1 signal(s)", "NVDA BUY")
    msg = message_from_bytes(base64.urlsafe_b64decode(raw.encode("ascii")))
    assert msg["From"] == "me@gmail.com"
    assert msg["To"] == "you@gmail.com"
    assert msg["Subject"] == "StockWatch — 1 signal(s)"
    assert "NVDA BUY" in msg.get_payload(decode=True).decode("utf-8")


def test_send_gmail_calls_users_messages_send():
    sent = {}

    class FakeMessages:
        def send(self, userId, body):
            sent["userId"] = userId
            sent["body"] = body
            return self

        def execute(self):
            sent["executed"] = True
            return {"id": "123"}

    class FakeUsers:
        def messages(self):
            return FakeMessages()

    class FakeService:
        def users(self):
            return FakeUsers()

    send_gmail(
        client_id="cid",
        client_secret="csec",
        refresh_token="rtok",
        from_addr="me@gmail.com",
        to_addr="me@gmail.com",
        subject="Subj",
        body="Body",
        service_factory=lambda creds: FakeService(),
    )

    assert sent["userId"] == "me"
    assert sent["executed"] is True
    assert "raw" in sent["body"]
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_gmail.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'core.gmail'`)

- [ ] **Step 3: Implement `core/gmail.py`, create `scripts/gmail_auth.py`, and remove `test_email.py`**

In `core/gmail.py`:
- Build `Credentials(token=None, refresh_token=refresh_token, token_uri="https://oauth2.googleapis.com/token", client_id=client_id, client_secret=client_secret, scopes=["https://www.googleapis.com/auth/gmail.send"])`.
- Default `service_factory` calls `googleapiclient.discovery.build("gmail", "v1", credentials=creds, cache_discovery=False)`.
- Call `service.users().messages().send(userId="me", body={"raw": raw}).execute()`.

In `scripts/gmail_auth.py`:
- CLI script using `google_auth_oauthlib.flow.InstalledAppFlow.from_client_config` with scope `https://www.googleapis.com/auth/gmail.send`, reading `GMAIL_CLIENT_ID` and `GMAIL_CLIENT_SECRET` from env or `--client-id` / `--client-secret` flags, running `run_local_server(port=0, access_type="offline", prompt="consent")`, and printing `GMAIL_REFRESH_TOKEN=<token>`.

Delete `test_email.py`.

- [ ] **Step 4: Run pytest and compile check**

Run: `pytest tests/test_gmail.py -v && python -m py_compile scripts/gmail_auth.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/gmail.py scripts/gmail_auth.py tests/test_gmail.py
git rm -f test_email.py
git commit -m "feat(gmail): add gmail api sender and oauth token script"
```

---

### Task 5: Notifier Refactor (Gmail-Only, Return Send Status)

**Files:**
- Modify: `core/notifier.py`
- Test: `tests/test_notifier.py`

**Interfaces:**
- Consumes: `core.gmail.send_gmail`
- Produces:
  - `core.notifier.format_summary(results: list[dict]) -> str`
  - `core.notifier.notify_summary(results: list[dict], config: dict, *, sender: Callable = send_gmail) -> bool` (returns `True` if an email was sent, `False` if no new signals or email disabled; raises on send error so caller can record failure and skip cooldown commit)
  - `core.notifier.send_failure_alert(error_summary: str, config: dict, *, sender: Callable = send_gmail) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_notifier.py`**

```python
import pytest
from core.notifier import format_summary, notify_summary, send_failure_alert

SAMPLE_RESULTS = [
    {
        "ticker": "NVDA",
        "signal": "buy",
        "direction": "▲",
        "latest_close": 125.5,
        "change_pct": 2.34,
        "methods": {"Vote": 4.0, "Candle": 1.0, "Gradient": 2.5},
        "_should_notify": True,
    },
    {
        "ticker": "GOOGL",
        "signal": "hold",
        "direction": "▼",
        "latest_close": 170.0,
        "change_pct": -0.5,
        "methods": {"Vote": 0.0, "Candle": 0.0, "Gradient": -0.5},
        "_should_notify": False,
    },
]

GMAIL_CFG = {
    "gmail": {
        "enabled": True,
        "client_id": "cid",
        "client_secret": "csec",
        "refresh_token": "rtok",
        "from_addr": "me@gmail.com",
        "to_addr": "me@gmail.com",
    }
}


def test_notify_summary_sends_when_new_signal_present():
    calls = []
    sent = notify_summary(SAMPLE_RESULTS, GMAIL_CFG, sender=lambda **kw: calls.append(kw))
    assert sent is True
    assert len(calls) == 1
    assert calls[0]["subject"] == "StockWatch — 1 signal(s)"
    assert "NVDA" in calls[0]["body"]
    assert "Vote:+4.0" in calls[0]["body"]


def test_notify_summary_skips_when_no_new_signals():
    calls = []
    quiet = [{**r, "_should_notify": False} for r in SAMPLE_RESULTS]
    sent = notify_summary(quiet, GMAIL_CFG, sender=lambda **kw: calls.append(kw))
    assert sent is False
    assert calls == []


def test_notify_summary_propagates_sender_failure():
    def boom(**kw):
        raise RuntimeError("gmail down")

    with pytest.raises(RuntimeError, match="gmail down"):
        notify_summary(SAMPLE_RESULTS, GMAIL_CFG, sender=boom)


def test_send_failure_alert_sends_when_enabled():
    calls = []
    assert send_failure_alert("3 consecutive runs failed", GMAIL_CFG, sender=lambda **kw: calls.append(kw)) is True
    assert "fetch failure" in calls[0]["subject"].lower()
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_notifier.py -v`
Expected: FAIL

- [ ] **Step 3: Rewrite `core/notifier.py` for Gmail API only**

Remove `gi`, `notify-send`, and `smtplib`. Keep `_format_price`, implement `format_summary(results)`, `notify_summary(results, config, *, sender=send_gmail) -> bool`, and `send_failure_alert(error_summary, config, *, sender=send_gmail) -> bool`. If `gmail.enabled` is truthy and `client_id`, `client_secret`, `refresh_token`, `from_addr` are present, call `sender(...)`.

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_notifier.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add core/notifier.py tests/test_notifier.py
git commit -m "refactor(notifier): send alerts via gmail api and drop desktop/smtp"
```

---

### Task 6: Health State & Run Orchestration (`core/health.py`, `core/main.py`)

**Files:**
- Create: `core/health.py`
- Modify: `core/main.py`
- Test: `tests/test_main.py`

**Interfaces:**
- Produces in `core/health.py`:
  - `HealthState(started_at: datetime)` with fields `last_run_started: datetime | None`, `last_run_finished: datetime | None`, `last_run_ok: bool | None`, `last_email_ok: bool | None`, `consecutive_fetch_failures: int`, `last_failure_alert_at: datetime | None`, `last_results: list[dict]`
  - `HealthState.evaluate(now: datetime, interval_minutes: int) -> dict` returning `{"ok": bool, "reason": str, "last_run_finished": str | None, "consecutive_fetch_failures": int}`
  - `get_health_state() -> HealthState`
- Produces in `core/main.py`:
  - `RunAlreadyInProgressError(RuntimeError)`
  - `run_analysis(config: Config | None = None, *, cooldown: CooldownStore | None = None, health: HealthState | None = None, now_fn: Callable[[], datetime] = ..., timeout_seconds: float = 600.0) -> dict`

- [ ] **Step 1: Write failing tests in `tests/test_main.py`**

```python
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
        run_analysis(_StubConfig(watchlist=("NVDA", "GOOGL")), cooldown=store, health=health, now_fn=lambda: t0 + timedelta(hours=i))

    assert len(alerts) == 1
    assert health.consecutive_fetch_failures == 4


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
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_main.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `core/health.py` and update `core/main.py`**

In `core/health.py`:
- Implement `HealthState` with `evaluate(now, interval_minutes)`:
  - Max age is `timedelta(minutes=2 * interval_minutes + 30)`.
  - Reference timestamp is `last_run_finished` if not `None`, else `started_at`.
  - Stale if `now - reference > max_age`.
  - Unhealthy if stale, `last_run_ok is False`, or `last_email_ok is False`.

In `core/main.py`:
- Use module-level `_RUN_LOCK = threading.Lock()`. If `_RUN_LOCK.acquire(blocking=False)` fails, raise `RunAlreadyInProgressError("Analysis run already in progress")`.
- Wrap the inner execution in a `concurrent.futures.ThreadPoolExecutor(max_workers=1)` with `future.result(timeout=timeout_seconds)` (default `600.0` seconds = 10 minutes).
- For each ticker, mark `result["_should_notify"] = not cooldown.is_cooling(ticker, now=now)` when `signal in ("buy", "sell")`, without committing yet.
- Call `notify_summary(results, cfg)`:
  - On success: commit `tickers_to_notify` to `cooldown`, set `health.last_email_ok = True`.
  - On exception: log error, do not commit cooldown, set `health.last_email_ok = False`.
- Track all-ticker fetch failures: if `len(watchlist) > 0` and every ticker raised during fetch/score, increment `health.consecutive_fetch_failures` and set `health.last_run_ok = False`; otherwise reset `consecutive_fetch_failures = 0` and set `health.last_run_ok = True`.
- When `health.consecutive_fetch_failures >= 3` and (`health.last_failure_alert_at is None` or `now - health.last_failure_alert_at >= timedelta(hours=24)`), call `send_failure_alert(...)` and record `health.last_failure_alert_at = now`.
- Keep `main()` as a thin CLI wrapper around `run_analysis()`.

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_main.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add core/health.py core/main.py tests/test_main.py
git commit -m "feat(main): add health state, single-flight deadline, and deferred cooldown commit"
```

---

### Task 7: Internal Scheduler (`core/scheduler.py`)

**Files:**
- Create: `core/scheduler.py`
- Test: `tests/test_scheduler.py`

**Interfaces:**
- Consumes: `core.main.run_analysis`, `core.main.RunAlreadyInProgressError`, `core.market.is_market_hours`
- Produces:
  - `core.scheduler.AnalysisScheduler(config: Config, *, run_fn: Callable = run_analysis, now_fn: Callable[[], datetime] = ..., market_open_fn: Callable = is_market_hours)`
  - `AnalysisScheduler.should_run(now: datetime | None = None) -> bool`
  - `AnalysisScheduler.tick() -> bool`
  - `AnalysisScheduler.start() -> None`
  - `AnalysisScheduler.shutdown() -> None`

- [ ] **Step 1: Write failing tests in `tests/test_scheduler.py`**

```python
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
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_scheduler.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `core/scheduler.py`**

- Track `started_at = now_fn()` and `last_run_at: datetime | None = None`.
- `should_run(now)`:
  - Reference is `last_run_at` if set, else `started_at`.
  - If `now - reference < timedelta(minutes=interval_minutes)`, return `False`.
  - If `market_hours.enabled` and not `market_open_fn(tz, open_time, close_time)`, return `False`.
  - Return `True`.
- `tick()` checks `should_run()`; if true, sets `last_run_at = now`, calls `run_fn(self.config)` (catching `RunAlreadyInProgressError`), and returns `True`.
- `start()` starts an APScheduler `BackgroundScheduler` adding `self.tick` every 5 minutes (` coalesce=True, max_instances=1`).

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_scheduler.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add core/scheduler.py tests/test_scheduler.py
git commit -m "feat(scheduler): add 5-minute wake scheduler with interval and market window checks"
```

---

### Task 8: FastAPI Web Application (`web/app.py`)

**Files:**
- Create: `web/__init__.py`
- Create: `web/app.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `core.config.Config`, `core.health.HealthState`, `core.health.get_health_state`, `core.main.run_analysis`, `core.main.RunAlreadyInProgressError`, `core.scheduler.AnalysisScheduler`
- Produces:
  - `web.app.create_app(*, config: Config | None = None, health: HealthState | None = None, run_fn: Callable = run_analysis, start_scheduler: bool = True) -> FastAPI`
  - `web.app.app` (module-level FastAPI instance)

- [ ] **Step 1: Write failing tests in `tests/test_app.py`**

```python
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
```

- [ ] **Step 2: Run pytest to verify failure**

Run: `pytest tests/test_app.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `web/app.py`**

- Use FastAPI `lifespan` context manager: if `start_scheduler` is `True`, create and start `AnalysisScheduler(cfg)` on startup and shut it down on exit.
- `GET /health`: evaluate `health.evaluate(datetime.now(timezone.utc), cfg.raw["schedule"]["interval_minutes"])`; return JSON with status 200 if `ok` else 503.
- `POST /run`: verify `X-Run-Token` header with `hmac.compare_digest` against `cfg.raw["run_token"]` (return 401 if missing/mismatch or token not configured). Call `run_fn(cfg)`; on `RunAlreadyInProgressError` return 409.
- `GET /`: return plain-text status summary showing service status, last run timestamp, and latest ticker signals from `health.last_results` (no secrets).
- Instantiate `app = create_app(start_scheduler=os.getenv("STOCKWATCH_DISABLE_SCHEDULER") != "1")` at module level.

- [ ] **Step 4: Run pytest to verify pass**

Run: `pytest tests/test_app.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add web/__init__.py web/app.py tests/test_app.py
git commit -m "feat(web): add fastapi service with health, manual run, and status endpoints"
```

---

### Task 9: Render Blueprint, Legacy Cleanup, and Documentation

**Files:**
- Create: `render.yaml`
- Delete: `install.sh`, `stockwatch.timer`
- Modify: `README.md`, `docs/CLAUDE.md`

- [ ] **Step 1: Create `render.yaml` and delete legacy systemd files**

`render.yaml`:
```yaml
services:
  - type: web
    name: stockwatch
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn web.app:app --host 0.0.0.0 --port $PORT --workers 1
    healthCheckPath: /health
    envVars:
      - key: STOCKWATCH_EMAIL_ENABLED
        value: "true"
      - key: STOCKWATCH_INTERVAL_MINUTES
        value: "60"
      - key: STOCKWATCH_MARKET_HOURS_ENABLED
        value: "true"
      - key: STOCKWATCH_MARKET_TIMEZONE
        value: Asia/Jakarta
      - key: STOCKWATCH_MARKET_OPEN
        value: "09:00"
      - key: STOCKWATCH_MARKET_CLOSE
        value: "16:00"
      - key: STOCKWATCH_EMAIL_FROM
        sync: false
      - key: STOCKWATCH_EMAIL_TO
        sync: false
      - key: GMAIL_CLIENT_ID
        sync: false
      - key: GMAIL_CLIENT_SECRET
        sync: false
      - key: GMAIL_REFRESH_TOKEN
        sync: false
      - key: STOCKWATCH_RUN_TOKEN
        sync: false
```

Delete `install.sh` and `stockwatch.timer` (`git rm -f install.sh stockwatch.timer`), and remove local untracked `alerts.db` if present.

- [ ] **Step 2: Update `README.md` and `docs/CLAUDE.md`**

Update `README.md` and `docs/CLAUDE.md` to reflect:
- FastAPI web service (`web/app.py`) + internal 5-minute scheduler (`core/scheduler.py`) + in-memory cooldown (`core/cooldown.py`) + health state (`core/health.py`) + Gmail API sender (`core/gmail.py`).
- Step-by-step setup for Google Cloud OAuth (personal Gmail, External consent screen published to avoid 7-day testing token expiry, `python scripts/gmail_auth.py`), Render free web service deploy via `render.yaml`, and UptimeRobot 10-minute `GET /health` monitor.
- Manual trigger usage: `curl -X POST -H "X-Run-Token: $STOCKWATCH_RUN_TOKEN" https://<service>.onrender.com/run`.

- [ ] **Step 3: Run full test suite and verify `render.yaml` parses**

Run: `pytest -v && python -c "import yaml; data = yaml.safe_load(open('render.yaml')); assert data['services'][0]['plan'] == 'free'"`
Expected: all tests pass and YAML assertion succeeds.

- [ ] **Step 4: Commit**

```bash
git add render.yaml README.md docs/CLAUDE.md
git rm -f install.sh stockwatch.timer
git commit -m "chore(deploy): add render blueprint, update docs, and remove systemd files"
```
