# StockWatch — AI Navigation Guide

## Project Structure

```
stockwatch/
├── config.yaml              # Static config: watchlist, analysis periods, thresholds
├── .env                     # Dynamic config: email, market hours, multi-timeframe
├── .env.example             # Template for .env with docs
├── core/                    # Python package (all logic)
│   ├── __init__.py
│   ├── config.py            # Config loader (yaml + env vars via python-dotenv)
│   ├── fetcher.py           # yfinance data pull (supports period + interval)
│   ├── analyzer.py          # Technical indicators: RSI, MACD, SMA, Bollinger Bands
│   ├── scorer.py            # Weighted voting → BUY / HOLD / SELL signal
│   ├── database.py          # SQLite alert log (cooldown per ticker per 24h)
│   ├── market.py            # Market hours check (timezone-aware)
│   ├── notifier.py          # Desktop (notify-send) + Email (SMTP) dispatch
│   └── main.py              # Orchestrator: fetch → analyze → score → notify
├── docs/
│   ├── PRD.md               # Future plans (Telegram, cloud)
│   └── CLAUDE.md            # This file
├── stockwatch.service       # systemd unit template
├── stockwatch.timer         # systemd timer (every hour)
├── install.sh               # Installs + enables systemd timer
├── test_email.py            # Smoke test for email
└── README.md                # Quick start guide
```

---

## Config System

Values merge: **env var > yaml default > hardcoded default**.

| Source | File | Contains |
|--------|------|----------|
| Static | `config.yaml` | `watchlist`, `analysis` (periods), `scoring` (thresholds), `schedule` |
| Dynamic | `.env` | `STOCKWATCH_*` vars for email, market hours, multi-timeframe |

Notable: `core/config.py` `Config.raw` property returns the merged dict used by all downstream functions.

---

## Scoring Algorithm (`core/scorer.py`)

**Weighted voting system.** Each indicator votes, scores sum, threshold determines signal.

| Indicator | Condition | Vote |
|-----------|-----------|------|
| RSI | < 30 (oversold) | **+3** buy |
| RSI | > 70 (overbought) | **-3** sell |
| MACD histogram | Crosses zero from below | **+2** buy |
| MACD histogram | Crosses zero from above | **-2** sell |
| Price vs Bollinger | Below lower band | **+2** buy |
| Price vs Bollinger | Above upper band | **-2** sell |
| SMA 50 vs 200 | Fast > Slow (golden cross) | **+2** buy |
| SMA 50 vs 200 | Fast < Slow (death cross) | **-2** sell |
| Volume | > 1.5x average | **±1** confirms direction |

Thresholds (from config or defaults):
- Score **≥ +5** → `BUY`
- Score **≤ -5** → `SELL`
- Else → `HOLD`

### How to swap the recommendation algorithm

1. Edit `core/scorer.py` → `score_ticker()` function
2. This is the **only** place signal logic lives
3. Change weights, add/remove indicators, or replace entirely (e.g., ML model)
4. Return dict must keep this shape:
   ```python
   {
       "ticker": str,
       "score": int,
       "signal": "buy" | "sell" | "hold",
       "latest_close": float,
       "change_pct": float,
       "direction": "▲" | "▼",
       "latest_rsi": float | None,
   }
   ```

### How to add a new indicator

1. Add the calculation to `core/analyzer.py` → `compute_all()` returns it
2. Add the vote logic to `core/scorer.py` → `score_ticker()` uses it
3. Add config keys to `config.yaml` under `analysis:` if configurable (e.g., period)

---

## Notification Pipeline (`core/notifier.py`)

`notify_summary(results, config_dict)` in `core/main.py`:

1. Filters results with signal `buy` or `sell`
2. Checks `_should_notify` flag (set by main.py after cooldown check)
3. Formats a table: `TICKER  SIGNAL  ▲/▼  PRICE  ±%`
4. Dispatches to **desktop** (notify-send) + **email** (SMTP)
5. Email config comes from `.env`: `STOCKWATCH_EMAIL_*`

---

## Data Flow

```
main()
  │
  ├── Config()                ← config.yaml + .env
  │
  ├── is_market_hours()       ← skip if outside hours (optional)
  │
  ├── For each ticker:
  │   ├── fetch_data()        ← yfinance (daily 1y, optionally hourly)
  │   ├── compute_all()       ← technical indicators
  │   ├── score_ticker()      ← weighted → BUY/HOLD/SELL
  │   ├── was_notified_recently()  ← SQLite cooldown check
  │   ├── log_alert()         ← SQLite insert
  │   └── result["_should_notify"] = True/False
  │
  └── notify_summary()        ← desktop + email
```

---

## Multi-Timeframe (optional)

When enabled via `STOCKWATCH_MULTI_TIMEFRAME_ENABLED=true`:
- Daily (1y) + Hourly (1mo) fetched separately
- Both scored independently
- Combined = `daily_score + (hourly_score × hourly_weight)`

---

## Key Commands

| Command | Purpose |
|---------|---------|
| `python -m core.main` | Run analysis once |
| `systemctl --user start stockwatch.service` | Run via systemd |
| `journalctl --user -u stockwatch.service` | View logs |
| `python test_email.py` | Smoke test email |
| `pip install -r requirements.txt` | Install deps |
| `bash install.sh` | Install systemd timer |

---

## Dependencies

```
pyyaml           Config loading
python-dotenv    .env file loading
yfinance         Yahoo Finance data
pandas           Data manipulation
numpy            Numerical ops
```

All in `requirements.txt`. No system packages needed (notify-send is assumed present on Linux).
