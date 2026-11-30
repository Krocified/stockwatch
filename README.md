# StockWatch

Stock monitoring that runs in the cloud, not on your PC. Analyzes technical
indicators on a schedule and emails you on strong buy/sell signals.

Runs as a free Render web service. Email goes out through the Gmail API.
UptimeRobot pings `/health` every 10 minutes so the free instance never sleeps.

[Architecture & AI guide](docs/CLAUDE.md) · [Design](docs/superpowers/specs/2026-11-30-stockwatch-cloud-revamp-design.md) · [Plan](docs/superpowers/plans/2026-12-01-stockwatch-cloud-revamp.md)

---

## How it works

```
UptimeRobot (10 min) --GET /health--> Render free web service
                                        |
                                        +-- scheduler wakes every 5 min
                                        |   runs analysis when interval + market hours allow
                                        +-- core/ analysis pipeline
                                        +-- in-memory cooldown (24h per ticker)
                                        +-- Gmail API --> your inbox
```

Scoring is a composite of three methods: weighted indicator vote, candlestick
patterns, and gradient scoring. Strong signals trigger one summary email.

## Deploy

1. **Google Cloud** (signed in as your personal Gmail): create a project,
   enable the Gmail API, configure the OAuth consent screen (External),
   publish the app (unverified warning is accepted), and create a Desktop
   OAuth client.
2. **Get a refresh token** locally:
   ```bash
   pip install -r requirements.txt
   GMAIL_CLIENT_ID=... GMAIL_CLIENT_SECRET=... python scripts/gmail_auth.py
   ```
3. **Render**: create a Blueprint from this repo (uses `render.yaml`, free
   plan), fill in the secret env vars, deploy.
4. **UptimeRobot**: HTTP monitor on `https://<service>.onrender.com/health`,
   10-minute interval.

## Configuration

| Source | File | Purpose |
|--------|------|---------|
| Static | `config.yaml` | Watchlist, analysis periods, scoring thresholds |
| Dynamic | env vars | Gmail API credentials, interval, market hours, run token |

| Env var | Purpose |
|---------|---------|
| `STOCKWATCH_INTERVAL_MINUTES` | Minimum minutes between runs (default 60) |
| `STOCKWATCH_COOLDOWN_HOURS` | Per-ticker alert cooldown (default 24) |
| `STOCKWATCH_RUN_TOKEN` | Secret for `POST /run` |
| `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET` / `GMAIL_REFRESH_TOKEN` | Gmail API auth |
| `STOCKWATCH_EMAIL_FROM` / `STOCKWATCH_EMAIL_TO` | Sender and recipient |
| `STOCKWATCH_MARKET_HOURS_ENABLED` + timezone/open/close | Market-hours filter |
| `STOCKWATCH_MULTI_TIMEFRAME_ENABLED` + hourly period/weight | Daily + hourly blend |

## Local run

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in Gmail API settings
python -m core.main    # run analysis once
uvicorn web.app:app --port 8000   # run the web service
```

## Endpoints

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Liveness + staleness (200/503); used by UptimeRobot |
| `POST /run` | Manual trigger; header `X-Run-Token: $STOCKWATCH_RUN_TOKEN` |
| `GET /` | Plain-text status: last run, latest signals |

```bash
curl -X POST -H "X-Run-Token: $STOCKWATCH_RUN_TOKEN" https://<service>.onrender.com/run
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```
