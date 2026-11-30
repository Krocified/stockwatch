from typing import Callable

from core.gmail import send_gmail


def format_summary(results: list[dict]) -> str:
    lines = []
    for r in results:
        pct = r.get("change_pct", 0)
        pct_str = f"{pct:+.2f}%" if pct != 0 else "  0.00%"
        price_str = _format_price(r["latest_close"])
        methods = r.get("methods", {})
        if methods:
            parts = " ".join(f"{k}:{v:+.1f}" for k, v in methods.items())
            lines.append(
                f"{r['ticker']:10s} {r['signal'].upper():5s} {r['direction']} {price_str:>8s} {pct_str}  [{parts}]"
            )
        else:
            lines.append(f"{r['ticker']:10s} {r['signal'].upper():5s} {r['direction']} {price_str:>8s} {pct_str}")
    return "\n".join(lines)


def _gmail_ready(gmail: dict) -> bool:
    if not gmail.get("enabled"):
        return False
    missing = [k for k in ("client_id", "client_secret", "refresh_token", "from_addr") if not gmail.get(k)]
    if missing:
        raise RuntimeError(f"Gmail is enabled but missing: {', '.join(missing)}")
    return True


def _send(gmail: dict, subject: str, body: str, sender: Callable) -> None:
    sender(
        client_id=gmail["client_id"],
        client_secret=gmail["client_secret"],
        refresh_token=gmail["refresh_token"],
        from_addr=gmail["from_addr"],
        to_addr=gmail.get("to_addr") or gmail["from_addr"],
        subject=subject,
        body=body,
    )


def notify_summary(results: list[dict], config: dict, *, sender: Callable = send_gmail) -> bool:
    signals = [r for r in results if r["signal"] in ("buy", "sell")]
    if not signals:
        return False

    if not any(r.get("_should_notify") for r in signals):
        return False

    gmail = config.get("gmail", {})
    if not _gmail_ready(gmail):
        return False

    body = f"StockWatch Report\n\n{format_summary(results)}"
    _send(gmail, f"StockWatch — {len(signals)} signal(s)", body, sender)
    return True


def send_failure_alert(error_summary: str, config: dict, *, sender: Callable = send_gmail) -> bool:
    gmail = config.get("gmail", {})
    if not _gmail_ready(gmail):
        return False

    _send(gmail, "StockWatch — data fetch failure", error_summary, sender)
    return True


def _format_price(price: float) -> str:
    if price == int(price):
        return f"{int(price):,}"
    return f"{price:,.2f}"
