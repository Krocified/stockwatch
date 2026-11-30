# StockWatch Cloud Revamp — Design

Date: 2026-11-30
Status: draft for approval

## Intent

Move StockWatch off the user's PC and onto Render.com's free tier. Keep the
existing analysis and alerting behavior. Deliver alerts by email through the
Gmail API. The user's computer is no longer required to be on.

## Why

Today the hourly systemd timer only runs while the PC is on, so alerts are
missed when it is off or asleep. The revamp makes monitoring always-on and
reachable from anywhere.

## Goals

- Preserve the existing analysis pipeline: watchlist, RSI/MACD/SMA/Bollinger
  indicators, candlestick patterns, gradient scoring, composite signal,
  configurable thresholds.
- Run on Render's free tier: $0/month total.
- Send email through the Gmail API over HTTPS (Render free blocks SMTP).
- Keep the service awake with UptimeRobot free-tier pings.
- Make the run cadence configurable by environment variable; no code change to
  adjust it.
- Provide a token-protected manual trigger endpoint.
- Preserve per-ticker cooldown so alerts are not repeated every run.

## Non-goals

- Web dashboard, watchlist management UI, settings UI (future PRD phase).
- Telegram or any interactive bot.
- Portfolio tracking, auto-trading, real-time tick data.
- Multi-user support or account system. Single user, single shared token.
- Browsing historical alerts.

## Anti-goals

- Any paid Render service.
- SMTP or Gmail app passwords (blocked on Render free).
- Dependence on GitHub Actions scheduled workflows.
- Desktop notifications in the cloud build.

## Constraints (verified against current docs)

- Render free web services sleep after 15 minutes without inbound traffic.
- Free workspace allowance: 750 instance hours/month, shared by all free
  services in the workspace.
- Free service filesystem is ephemeral: lost on deploy and restart.
- Render free web services block outbound SMTP on ports 25, 465, 587
  (changelog, Sep 2025). HTTPS outbound is fine.
- Render cron jobs have no free tier ($1/month minimum) and cannot mount a
  persistent disk.
- UptimeRobot free plan supports HTTP monitor intervals down to 5 minutes; we
  use 10 minutes. A ping every 10 minutes stays inside the 15-minute idle
  window, so the service stays awake continuously: ~730-744 instance
  hours/month, inside the 750-hour cap but with almost no headroom for a
  second free service in the same workspace.
- Gmail API is free and quota-based, over HTTPS. An OAuth app left in
  "Testing" publishing status expires refresh tokens after 7 days. Publishing
  the app (unverified, warning screen) removes the 7-day expiry. `gmail.send`
  is a sensitive scope; an unverified published app is limited to 100 users,
  which is fine for one user.
- yfinance can be rate-limited or blocked from datacenter IPs. The pipeline
  must tolerate transient fetch failures.

## Approaches considered

**A. Render Cron Job + free Key Value — $1/month.**
Hourly cron runs the analysis; cooldown in Key Value. Reliable scheduler and
run history, but not free. Rejected: the user chose the free path.

**B. Free web service + external keepalive — $0. Chosen.**
A free Render web service runs the app. UptimeRobot pings `/health` every
10 minutes so the service never sleeps, and an internal scheduler triggers the
analysis on the configured interval. No external cron service needed.

**C. Paid background worker + persistent disk — $7.25/month.**
Always-on process, internal timer, SQLite on disk unchanged. Rejected:
overkill for the same result.

B was originally sketched with GitHub Actions pinging a `/run` endpoint. The
user's UptimeRobot keepalive changes that: with the service kept awake, the
scheduler can live inside the process, which removes the GitHub Actions
dependency and its delay and 60-day-disable problems. `/run` remains as a
manual trigger only.

## Chosen design

```
UptimeRobot (10 min) --GET /health--> Render free web service
                                        |
                                        +-- APScheduler: analysis every N minutes
                                        +-- core/ analysis pipeline (unchanged logic)
                                        +-- in-memory cooldown store
                                        +-- Gmail API (HTTPS) --> user inbox
```

### Components

- `web/app.py` — FastAPI application.
  - `GET /health` — liveness plus staleness. 200 while healthy; 503 when the
    last completed run is older than `2 x interval + 30 min`, or the last run
    failed, or the last email send failed. UptimeRobot alerts by email on
    non-200, which gives an independent failure channel. Does not touch
    yfinance or Gmail itself.
  - `POST /run` — manual trigger; requires header `X-Run-Token` matching
    `STOCKWATCH_RUN_TOKEN`. Runs inline, shares the single-flight lock, returns
    409 if a run is already in progress, and is bounded by the run deadline.
  - `GET /` — minimal status page or plain text: last run time, latest
    signals, no secrets. Exact presentation left to the builder.
  - Starts APScheduler on app startup, single process, single worker (one
    uvicorn worker only, so the scheduler is not duplicated).
- `core/scheduler.py` — wraps APScheduler `BackgroundScheduler`. Wakes every
  5 minutes (cheap) and starts a run when both conditions hold: at least
  `STOCKWATCH_INTERVAL_MINUTES` have passed since the last run started, and
  the market-hours filter (if enabled) allows it. Decoupling the wake-up
  frequency from the run cadence means a 1440-minute interval never gets
  skipped because the single daily tick lands outside the market window.
  Single-flight: no overlapping runs; `max_instances=1`, `coalesce=True`.
  First scheduled run waits one interval after startup; `/run` covers manual
  runs.
- `core/main.py` — refactor `main()` into a callable `run_analysis()` that
  returns results, so both the scheduler and `/run` use it. Market-hours
  filter behavior unchanged.
- `core/gmail.py` — Gmail API sender. Builds the same plain-text summary as
  today and sends via `users.messages.send`. Env: `GMAIL_CLIENT_ID`,
  `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `STOCKWATCH_EMAIL_FROM`,
  `STOCKWATCH_EMAIL_TO`. Failures are logged and do not crash the run.
- `scripts/gmail_auth.py` — one-time local OAuth flow using a Desktop OAuth
  client; prints the refresh token to paste into Render env vars.
- `core/cooldown.py` — in-process dict `{ticker: last_alert_utc}` replacing
  SQLite. Cooldown hours still configurable. State is lost on deploy/restart;
  worst case is one duplicate email. (Render free Key Value has the same
  wipe-on-restart behavior and adds a service, so it is not used.)
- `render.yaml` — blueprint: Python web service on the free plan, build
  command `pip install -r requirements.txt`, start command
  `uvicorn web.app:app --host 0.0.0.0 --port $PORT`, env vars declared with
  `sync: false` for secrets.

### Removed

- systemd unit and timer, `install.sh` (local-only deployment).
- Desktop notification code (`notify-send`, `gi`/libnotify) — no desktop in
  the cloud.
- SMTP email path (`smtplib`) and its `.env` variables.
- SQLite `database.py` and `alerts.db`.
- `test_email.py` is replaced by a Gmail API smoke script.

### Run flow

Scheduler tick (or manual `/run`) → if market-hours filter enabled and market
closed, skip → for each ticker: fetch daily data (and hourly if multi-timeframe
enabled) → compute indicators → composite score → if signal is buy/sell and
not in cooldown, mark for notification → send one summary email if any ticker
is marked → only after a successful send, commit cooldown timestamps for the
tickers in that email.

### Error handling

- Per-ticker try/except as today; one bad ticker does not abort the run.
- yfinance calls get a per-call timeout (30s) and 2 retries with exponential
  backoff.
- The whole run is wrapped in a 10-minute deadline. A hung call cannot hold
  the single-flight lock forever.
- If every ticker fetch fails for 3 consecutive runs, send one failure email
  (itself subject to a 24h cooldown). This covers a persistent Yahoo block on
  Render's datacenter IPs. No fallback data source is in scope.
- Gmail send failure is logged and does not crash the run. Cooldown is not
  committed, so the next run retries the alert. If the send actually succeeded
  but the response was lost, the worst case is one duplicate email.
- `/health` reflects last-run staleness and last-run/email failure; it never
  calls yfinance or Gmail.

### Configuration

Kept: `config.yaml` for watchlist, analysis periods, scoring thresholds.
Kept as env vars: email addresses, market-hours filter, multi-timeframe.
New env vars:

- `STOCKWATCH_INTERVAL_MINUTES` — run cadence, default 60.
- `STOCKWATCH_RUN_TOKEN` — shared secret for `/run`.
- `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`.

### Deployment (user steps)

1. Google Cloud, signed in as the personal Gmail account
   (`your-personal-gmail@gmail.com`): create a project, enable the Gmail API,
   configure the OAuth consent screen (External), publish the app (unverified
   warning is accepted), and create a Desktop OAuth client.
2. Run `python scripts/gmail_auth.py` locally once; copy the refresh token.
3. Push the repo to GitHub (public or private; no CI needed).
4. Render: create a web service from the repo on the free plan; set env vars;
   deploy.
5. UptimeRobot: HTTP monitor on `https://<service>.onrender.com/health`,
   10-minute interval.

### Costs

Render $0, UptimeRobot $0, Gmail API $0. No paid components.

## Assumptions

- This is the only free web service in the Render workspace. 24/7 keepalive
  uses ~744 of the shared 750 instance hours/month. If another free service is
  added, we need a nightly sleep window or a different host.
- The market-hours filter (currently enabled, Asia/Jakarta 09:00-16:00) applies
  to all tickers. The watchlist mixes IDX and US tickers, but signals come from
  daily candles, so the run window does not change the signal materially.
  Per-exchange windows are out of scope. Because the scheduler wakes every
  5 minutes and only runs when due and allowed, a long interval is never
  silently skipped.
- The personal Gmail account (`your-personal-gmail@gmail.com`) owns the OAuth token
  and is both sender and recipient. The Gmail API sends as the authenticated
  account; the From header must match it or a verified alias, so the Datasaur
  Workspace From address is dropped.

## Decisions made by me (flag for review)

- Cadence via interval minutes, default 60. The user said hourly is not
  required; 1440 for daily is a config change.
- Scheduler wakes every 5 minutes and runs only when due and allowed.
- Cooldown is in-memory rather than an external store; committed only after a
  successful email send.
- FastAPI + uvicorn as the web framework (PRD allowed Flask or FastAPI).
- `/run` protected by a shared token header, inline execution, 409 while busy.
- `/health` reports staleness and degraded state so UptimeRobot becomes an
  independent failure channel.
- yfinance: 30s per-call timeout, 2 retries, 10-minute run deadline. No
  fallback data source. Failure email after 3 consecutive all-ticker failures.
- Desktop/SMTP/SQLite code removed rather than kept dormant.

## Left to the builder

- Exact shape of the `/` status page (plain text or minimal HTML).
- Backoff constants for yfinance retries.
- Whether to expose a cron-expression config in addition to interval minutes.
- Test strategy and smoke-test scripts.
