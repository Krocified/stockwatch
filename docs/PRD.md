# StockWatch — Product Requirements Document

## Overview

StockWatch is a personal stock monitoring CLI that periodically analyzes technical indicators, scores stocks, and sends notifications on strong buy/sell signals. Currently runs locally via systemd timer, notifies via desktop popups + email.

---

## Implemented: Composite Scoring System

Three independent scoring methods are averaged into a final signal. Each ticker report shows per-method breakdown:

```
BBCA.JK    BUY  ▲  9,850  +1.23%  [Vote:+4.0 Candle:+1.0 Gradient:+2.5]
```

### Method 1: Weighted Vote
The original algorithm — binary-threshold indicator voting (RSI, MACD cross, Bollinger position, SMA cross, volume confirmation). Each indicator contributes ±2–3 when its threshold is breached.

### Method 2: Candlestick Patterns
Short-term timing from OHLCV data:
- **Bullish/Bearish Engulfing** (±2) — 2-candle reversal pattern
- **Hammer** (+1/+2) — long lower wick after downtrend
- **Shooting Star** (-1/-2) — long upper wick after uptrend
- **Doji at extremes** (±1) — indecision at RSI overbought/oversold

### Method 3: Gradient Scoring
Same indicators as Weighted Vote but scored continuously instead of binary:
- RSI maps [0,30] → [+3, 0] and [70,100] → [0, -3]
- MACD histogram scaled by recent volatility
- Bollinger %B proportional to distance from bands
- SMA slope over last 5 periods

### Composite
Average of all three method scores. Configurable via `strong_buy_threshold` / `strong_sell_threshold` in `config.yaml`. Requires confluence — a strong signal from one method alone won't trigger unless at least one other method agrees.

---

## Goals (Future)

### G1. Replace email with Telegram for faster, interactive notifications
### G2. Enable on-demand queries (`/status`, `/check BBCA.JK`) via Telegram bot
### G3. Migrate to always-on cloud hosting for zero-downtime, cheap operation
### G4. Web dashboard to manage watchlist, view signals, and control settings without touching config files

---

## Feature: Telegram Bot (G1 + G2)

### Outbound Notifications (G1)
- Swap `send_email` → `requests.post` to Telegram Bot API
- Notification now includes per-method score breakdown (`[Vote:+4 Candle:+1 Grad:+2]`)
- Same formatted summary pushed to a Telegram chat
- No dependencies beyond `requests` (already pulled by yfinance)
- Free, instant delivery

### Interactive Commands (G2)
- `/start` — welcome + help
- `/status` — run analysis now, return summary inline
- `/check BBCA.JK` — deep dive on a single ticker (RSI, MACD, BB, all indicators)
- `/watch add BBCA.JK` — modify watchlist on the fly
- `/watch list` — current watchlist
- `/alert on` / `/alert off` — toggle notifications

### Architecture

**Option A — Separate Bot Daemon (recommended)**
```
systemd service                  systemd service
stockwatch.timer                 stockwatch-bot.service
       │                               │
       v                               v
  core/main.py                    core/bot.py
   (oneshot, 1h)                  (persistent, polling)
       │                               │
       └─────── Telegram API ──────────┘
```
- Timer triggers analysis → pushes notification via API
- Bot daemon runs continuously, listens for `/commands`, replies inline
- Both share SQLite for cooldown DB

**Option B — All-in-One**
- Merge polling loop into main.py
- Runs continuously as a single daemon (not oneshot)
- Simpler but conflates concerns

**Effort:** ~2-3 hours (bot daemon + command handlers)

---

## Feature: Cloud Hosting (G3)

### Option 1: AWS Lambda (timer-only, no bot)

```
EventBridge (0 * * * ? *)
       │
       v
  Lambda (Python 3.x)
       │
       ├── yfinance → analyze → score
       ├── DynamoDB (cooldown)
       └── Telegram API → push notification
```

| Concern | Solution |
|---------|----------|
| 1-hour timer | EventBridge Scheduler (cron expression) |
| State/cooldown | DynamoDB (free tier: 25GB) |
| Env vars | Lambda environment variables |
| Dependencies | Lambda layer or container image |
| Cost | **$0/month** (free tier covers all) |
| Desktop notifications | Drop (no desktop in cloud) |

**Trade-off:** No interactive bot (Lambda is stateless, max 15-min execution). Notifications only.

### Option 2: Oracle Cloud Always Free VM (full setup)

- 4 OCPU ARM, 24 GB RAM — **$0/month**
- Run both `stockwatch.timer` + `stockwatch-bot` as systemd services
- Persistent, full control, supports interactive bot
- Requires periodic OS updates (unattended-upgrades)

### Option 3: Fly.io

- Free 3 shared VMs (256MB each)
- `Dockerfile` → `fly deploy`
- Persistent, global CDN, supports WebSocket (useful for Telegram bot)
- Good middle-ground between Lambda and full VM

### Recommendation

| Criterion | Lambda | Oracle VM | Fly.io |
|-----------|--------|-----------|--------|
| Interactive bot | ❌ | ✅ | ✅ |
| $0 cost | ✅ | ✅ | ✅ |
| Setup effort | Low | Medium | Medium |
| Maintenance | None | Some | Minimal |
| Always-on | ✅ | ✅ | ✅ |

**Phase 1:** Lambda (timer-only, notifications via Telegram, $0)
**Phase 2:** Add a free Fly.io VM for the interactive bot (also $0, or ~$2/mo for more RAM)

---

## Future Phases Summary

| Phase | Feature | Time | Cost | Status |
|-------|---------|------|------|--------|
| 0 | Composite scoring (3-method average + candle patterns + gradient) | — | $0 | ✅ Done |
| 1 | Telegram outbound (replace email) | ~1h | $0 | 🕐 |
| 2 | Telegram bot commands (`/status`, `/check`) | ~2h | $0 | 🕐 |
| 3 | Lambda migration (timer + cooldown → DynamoDB) | ~3h | $0 | 🕐 |
| 4 | Fly.io bot daemon (interactive, always-on) | ~2h | $0 | 🕐 |

---

---

## Feature: Web Dashboard / App Interface

A lightweight UI to manage watchlists, view signals, and control settings — without touching config files.

### Target Users
- You, on any device (phone, tablet, laptop)
- Quick glance at signals without SSH'ing into the box

### Capabilities

**Watchlist Management**
- Browse a searchable catalog of stocks (powered by yfinance ticker search)
- Add/remove tickers with one click
- Persist changes back to `config.yaml` (or a separate DB)

**Dashboard View**
- Live signal grid: TICKER · SIGNAL · PRICE · ▲/▼ · % CHANGE · RSI
- Sort by signal strength (strongest buy first)
- Click into a ticker for deep dive (RSI chart, MACD, BB, SMA cross)

**Settings Panel**
- Toggle market hours filter, multi-timeframe, cooldown period
- Change notification channels (desktop on/off, email on/off)
- Edit analysis parameters (RSI period, SMA windows, BB std)
- All changes written back to `.env` / `config.yaml`

**Alert History**
- Scrollable log of past notifications with timestamps
- Filter by ticker or signal type

### Architecture Options

**Option A — Local Flask App (simplest)**
```
stockwatch/
└── web/
    ├── app.py              # Flask/FastAPI server
    ├── templates/          # Jinja2 HTML (no JS build step)
    └── static/             # CSS, minimal JS
```
- `python web/app.py` — runs on localhost:5000
- Reads/writes `config.yaml` + `.env` + SQLite directly
- Zero new infrastructure, zero cost
- Pair with a systemd service for auto-start

**Option B — SPA + API (if you want a polished UI)**
```
web/
├── api/                    # FastAPI backend
│   ├── routes/
│   │   ├── watchlist.py    # GET/POST/DELETE /api/watchlist
│   │   ├── signals.py      # GET /api/signals (latest run)
│   │   └── settings.py     # GET/PUT /api/settings
│   └── main.py
└── ui/                     # React / Vue SPA
    ├── src/
    └── package.json
```
- Backend reads config from `.env` + `config.yaml` + SQLite
- Frontend talks to backend API, renders in browser
- Requires Node.js build step, but much slicker UX

**Option C — Cloud Hosted Dashboard (if on Fly.io / Oracle VM)**
- Same SPA + API from Option B
- Deployed alongside the bot daemon
- Accessible from any device at `https://stockwatch.fly.dev`
- Add auth via a simple token or Tailscale

### Effort

| Option | Time | Cost |
|--------|------|------|
| A (Flask, local) | ~3-4h | $0 |
| B (SPA + API, local) | ~8-10h | $0 |
| C (Cloud hosted) | +2-3h on top of B | $0–$2/mo |

---

## Future Phases Summary (Updated)

| Phase | Feature | Time | Cost | Status |
|-------|---------|------|------|--------|
| 0 | Composite scoring (3-method average + candle patterns + gradient) | — | $0 | ✅ Done |
| 1 | Telegram outbound (replace email) | ~1h | $0 | 🕐 |
| 2 | Telegram bot commands (`/status`, `/check`) | ~2h | $0 | 🕐 |
| 3 | Lambda migration (timer + cooldown → DynamoDB) | ~3h | $0 | 🕐 |
| 4 | Web dashboard — Flask, local (manage watchlist + view signals) | ~3-4h | $0 | 🕐 |
| 5 | Fly.io bot daemon (interactive, always-on) | ~2h | $0 | 🕐 |
| 6 | Dashboard — cloud-hosted SPA + API | ~8-10h | $0–$2/mo | 🕐 |

---

## Non-Goals

- Auto-trading (user must execute trades manually)
- Real-time tick data (daily/hourly is sufficient)
- Portfolio tracking / P&L
- Native mobile app (web dashboard + Telegram covers mobile needs)
