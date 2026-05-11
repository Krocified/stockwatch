# StockWatcher — Plan

## Overview

A Python-based stock monitoring CLI that runs periodically via systemd timer, analyzes technical indicators, and sends desktop + WhatsApp notifications for strong buy/sell signals — max 1 alert per ticker per day.

---

## Architecture

```
systemd timer (every 30min)
       │
       v
  main.py ──► fetcher.py ──► yfinance (Yahoo Finance)
       │
       v
  analyzer.py ──► pandas/numpy ──► RSI, MACD, SMA, Bollinger
       │
       v
  scorer.py ──► weighted scoring ──► "strong buy" / "hold" / "strong sell"
       │
       v
  notifier.py ──► libnotify (desktop) + pywhatkit/twilio (WhatsApp)
       │
       v
  database.py ──► SQLite ──► alert cooldown (1 per ticker per day)
```

---

## Directory Structure

```
stockwatcher/
├── config.yaml              # Watchlist, thresholds, preferences
├── pyproject.toml           # Package config + deps
├── requirements.txt         # Pip dependencies
├── install.sh               # systemd unit install helper
├── stockwatcher.timer       # systemd timer unit
├── stockwatcher.service     # systemd service unit
└── stockwatcher/
    ├── __init__.py
    ├── main.py              # CLI entrypoint, orchestrator
    ├── fetcher.py           # Fetch OHLCV data via yfinance
    ├── analyzer.py          # Technical indicator calculations
    ├── scorer.py            # Signal scoring & threshold logic
    ├── notifier.py          # Desktop + WhatsApp notification dispatch
    ├── database.py          # SQLite (alert log, cooldown)
    └── config.py            # YAML config loader
```

---

## Technical Indicators (Analyzer)

| Indicator        | Purpose                                           |
|------------------|---------------------------------------------------|
| RSI (14)         | Overbought (>70) / Oversold (<30)                 |
| MACD             | Signal line crossovers                            |
| SMA 50/200       | Golden cross / death cross detection              |
| Bollinger Bands  | Price touching lower band = oversold, upper = overbought |
| Volume SMA       | Volume spike confirmation                         |

---

## Scoring System (Scorer)

Each indicator votes. Weighted composite score:

- **RSI oversold** (<30): +3 (buy) | **RSI overbought** (>70): -3 (sell)
- **MACD bullish cross**: +2 | **bearish cross**: -2
- **Price < lower Bollinger**: +2 | **Price > upper Bollinger**: -2
- **Golden cross** (SMA50 > SMA200): +2 | **Death cross**: -2
- **Volume > 1.5x avg**: +1 (confirms signal)

**Thresholds**:
- Score ≥ +5  → **Strong Buy** → notify
- Score ≤ -5  → **Strong Sell** → notify (optional, could filter to only buy)
- Otherwise → **Hold** → silent

---

## Database (Database)

SQLite schema:

```sql
CREATE TABLE alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    signal TEXT NOT NULL,       -- 'buy' or 'sell'
    score INTEGER NOT NULL,
    notified_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

Cooldown logic: before notifying, check if `alerts` has an entry for `ticker` with `notified_at` within the last 24 hours. If yes, skip.

---

## Notifications (Notifier)

### Desktop (primary)
- Uses `notify-send` (libnotify). Persistent with urgency=critical.
- Falls back to `plyer` Python lib if cross-platform needed later.

### WhatsApp (secondary)
- Two options:
  - **Option A (simple)**: `pywhatkit` — sends via WhatsApp Web automation. Free, but needs a browser session and may be flaky.
  - **Option B (reliable)**: Twilio API for WhatsApp Business. Costs ~$0.005/message but is production-grade.
- Start with Option A (free, easy), document Option B as upgrade path.

---

## Configuration (config.yaml)

```yaml
watchlist:
  - AAPL
  - GOOGL
  - MSFT
  - TSLA
  - ^JKSE          # Indonesian index example

analysis:
  rsi_period: 14
  sma_fast: 50
  sma_slow: 200
  bb_period: 20
  bb_std: 2

scoring:
  strong_buy_threshold: 5
  strong_sell_threshold: -5

notifications:
  desktop: true
  whatsapp: false           # opt-in
  whatsapp_phone: "+62812xxxxxx"  # with country code
  cooldown_hours: 24

schedule:
  # systemd timer interval
  interval_minutes: 30
  # Only run during market hours (optional)
  market_hours_only: false
```

---

## Execution Flow (main.py)

1. Load config
2. For each ticker in watchlist:
   a. Fetch last 200 days of daily OHLCV (yfinance)
   b. Compute technical indicators (analyzer)
   c. Compute signal score (scorer)
   d. If score exceeds threshold:
      - Check DB cooldown for this ticker
      - If not notified in 24h → fire notifications
      - Log alert to DB
3. Exit (systemd timer re-invokes)

---

## systemd Timer Setup

- `stockwatcher.timer`: runs `stockwatcher.service` every 30 minutes.
- `stockwatcher.service`: executes the Python CLI.
- `install.sh` script copies units to `~/.config/systemd/user/` and enables the timer.

---

## Implementation Order (Phases)

### Phase 1 — Core
- [ ] Project scaffolding (pyproject.toml, deps)
- [ ] `config.py` — load YAML
- [ ] `fetcher.py` — pull stock data via yfinance
- [ ] `analyzer.py` — RSI, MACD, SMA, Bollinger

### Phase 2 — Intelligence
- [ ] `scorer.py` — weighted scoring, threshold logic
- [ ] `database.py` — SQLite setup, cooldown queries

### Phase 3 — Delivery
- [ ] `notifier.py` — desktop notify-send
- [ ] `main.py` — orchestrator wiring

### Phase 4 — Operations
- [ ] systemd timer + service units
- [ ] `install.sh`
- [ ] Test run on a few tickers for a week

### Phase 5 — Optional
- [ ] WhatsApp integration (pywhatkit)
- [ ] Market-hours-only scheduling
- [ ] Multiple timeframe analysis (daily + hourly)
