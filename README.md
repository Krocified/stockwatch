# StockWatch

A Python-based stock monitoring CLI that analyzes technical indicators and notifies you on strong buy/sell signals.

Runs locally via systemd timer (every hour). Notifies via desktop popups and email.

[Architecture & AI guide](docs/CLAUDE.md) · [Future plans](docs/PRD.md) · [Install](#install) · [Config](#configuration)

---

## Quick Start

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in your settings
python -m core.main           # run once
bash install.sh               # enable hourly timer
```

## Configuration

| Source | File | Purpose |
|--------|------|---------|
| Static | `config.yaml` | Watchlist, analysis periods, scoring thresholds |
| Dynamic | `.env` | Email SMTP, market hours, multi-timeframe |

## Commands

| Command | What it does |
|---------|-------------|
| `python -m core.main` | Analyze all stocks once |
| `python test_email.py` | Smoke test email delivery |
| `systemctl --user status stockwatch.timer` | Check timer |
| `journalctl --user -u stockwatch.service` | View logs |
| `bash install.sh` | Install/enable systemd timer |

## Notifications

When a strong signal fires, you get:
- **Desktop** — `notify-send` popup (persistent, critical priority)
- **Email** — SMTP to your inbox

Format per stock: `TICKER  BUY/HOLD/SELL  ▲/▼  PRICE  ±%`
