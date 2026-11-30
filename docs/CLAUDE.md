# StockWatch — AI Navigation Guide

## Project Structure

```
stockwatch/
├── config.yaml              # Static config: watchlist, analysis periods, thresholds
├── .env.example             # Template for local env vars
├── core/                    # Python package (all logic)
│   ├── config.py            # Config loader (yaml + env vars via python-dotenv)
│   ├── fetcher.py           # yfinance pull with timeout + retries
│   ├── analyzer.py          # Technical indicators: RSI, MACD, SMA, Bollinger Bands
│   ├── scorer.py            # Composite scoring → BUY / HOLD / SELL signal
│   ├── cooldown.py          # In-memory per-ticker alert cooldown
│   ├── health.py            # Run/email health + staleness for /health
│   ├── market.py            # Market hours check (timezone-aware)
│   ├── gmail.py             # Gmail API sender (HTTPS, no SMTP)
│   ├── notifier.py          # Summary formatting + email dispatch
│   ├── scheduler.py         # 5-min wake scheduler, interval + market window
│   └── main.py              # run_analysis(): fetch → analyze → score → email
├── web/
│   └── app.py               # FastAPI: /health, /run, / + scheduler lifespan
├── scripts/
│   └── gmail_auth.py        # One-time local OAuth → refresh token
├── render.yaml              # Render Blueprint (free web service)
├── tests/                   # pytest suite
└── docs/                    # PRD, specs, plans, this guide
```

---

## Config System

Values merge: **env var > yaml default > hardcoded default**.

| Source | File | Contains |
|--------|------|----------|
| Static | `config.yaml` | `watchlist`, `analysis` (periods), `scoring` (thresholds), `schedule` |
| Dynamic | env vars | Gmail API credentials, interval, cooldown, market hours, multi-timeframe, run token |

`core/config.py` `Config.raw` returns the merged dict used by all downstream functions.

---

## Scoring (`core/scorer.py`)

Composite of three methods, averaged:

1. **Weighted vote** — RSI, MACD cross, Bollinger position, SMA cross, volume.
2. **Candlestick patterns** — engulfing, hammer, shooting star, doji at extremes.
3. **Gradient scoring** — continuous versions of RSI/MACD/BB/SMA slope.

`score_composite()` returns:

```python
{
    "ticker": str,
    "score": float,
    "signal": "buy" | "sell" | "hold",
    "latest_close": float,
    "change_pct": float,
    "direction": "▲" | "▼",
    "latest_rsi": float | None,
    "methods": {"Vote": float, "Candle": float, "Gradient": float},
}
```

Thresholds come from `config.yaml` `scoring.strong_buy_threshold` /
`strong_sell_threshold`.

---

## Run Flow

`core/main.py` → `run_analysis()` (single-flight lock, 10-minute deadline):

1. Market-hours filter (if enabled) → skip outside hours.
2. Per ticker: `fetch_data()` → `compute_all()` → `score_composite()`.
3. Optional multi-timeframe blend: `daily + hourly * hourly_weight`.
4. Buy/sell signal not in cooldown → mark `_should_notify`.
5. `notify_summary()` sends one email; **cooldown commits only after a successful send**.
6. All-ticker fetch failure for 3 consecutive runs → one failure email (24h cooldown).
7. `HealthState` updated for `/health` (staleness = `2 × interval + 30 min`).

---

## Scheduler (`core/scheduler.py`)

APScheduler wakes every 5 minutes. A run starts when the configured interval has
elapsed **and** the market-hours filter allows it. This decouples wake-up
frequency from run cadence, so `STOCKWATCH_INTERVAL_MINUTES=1440` never misses
the market window.

---

## Web Service (`web/app.py`)

| Endpoint | Behavior |
|----------|----------|
| `GET /health` | 200 healthy; 503 when stale, last run failed, or last email failed |
| `POST /run` | Manual run; requires `X-Run-Token`; 409 if a run is in progress |
| `GET /` | Plain-text status: last run + latest signals |

Single uvicorn worker only — cooldown, health, and scheduler are in-process.

---

## Hosting Constraints

- Render free web service: sleeps after 15 min idle; UptimeRobot pings `/health`
  every 10 min to keep it awake (~744 of the shared 750 instance-hours/month).
- Render free blocks outbound SMTP (25/465/587) — email must use the Gmail API.
- Filesystem is ephemeral; no SQLite. Cooldown is in-memory (resets on restart).
- Gmail OAuth app must be published (unverified) or refresh tokens expire in 7 days.

---

## Key Commands

| Command | Purpose |
|---------|---------|
| `python -m core.main` | Run analysis once |
| `uvicorn web.app:app --port 8000` | Run the web service locally |
| `python scripts/gmail_auth.py` | Get a Gmail refresh token |
| `pytest -q` | Run tests |
| `pip install -r requirements-dev.txt` | Install deps |

---

## Dependencies

```
fastapi / uvicorn     Web service
apscheduler           Internal scheduler
google-api-python-client / google-auth / google-auth-oauthlib   Gmail API
yfinance              Yahoo Finance data
pandas / numpy        Data and indicators
pyyaml / python-dotenv  Config loading
```
