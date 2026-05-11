#!/usr/bin/env python3
"""Smoke test: fetches latest data and sends a properly formatted email."""

from core.analyzer import compute_all
from core.config import Config
from core.fetcher import fetch_data
from core.notifier import _format_price, send_email
from core.scorer import score_ticker


def main() -> None:
    config = Config()
    cfg = config.raw
    email = cfg["email"]

    if not email.get("enabled") or not email.get("smtp_user") or not email.get("smtp_pass"):
        print("❌ Email not configured. Fill in STOCKWATCH_EMAIL_* in .env")
        return

    lines = []
    for ticker in config.watchlist:
        df = fetch_data(ticker, period="1mo")
        indicators = compute_all(df, cfg)
        result = score_ticker(ticker, indicators, df, cfg)
        pct = result["change_pct"]
        pct_str = f"{pct:+.2f}%" if pct != 0 else "  0.00%"
        price_str = _format_price(result["latest_close"])
        lines.append(f"{ticker:10s} {result['signal'].upper():5s} {result['direction']} {price_str:>8s} {pct_str}")

    message = "\n".join(lines)
    print("Sending:\n" + message)

    send_email(
        smtp_server=email["smtp_server"],
        smtp_port=email["smtp_port"],
        smtp_user=email["smtp_user"],
        smtp_pass=email["smtp_pass"],
        from_addr=email.get("from_addr") or email["smtp_user"],
        to_addr=email.get("to_addr") or email["smtp_user"],
        subject="StockWatch Smoke Test",
        body=f"StockWatch Report\n\n{message}",
    )


if __name__ == "__main__":
    main()
