import os
import smtplib
import subprocess
from email.mime.text import MIMEText

YAHOO_URL = "https://finance.yahoo.com/quote/{}"


def send_notification(title: str, message: str, url: str | None = None) -> None:
    try:
        _send_gi_notification(title, message, url)
    except Exception:
        _send_notify_send(title, message)


def _send_notify_send(title: str, message: str) -> None:
    subprocess.run(
        ["notify-send", "-u", "critical", "-t", "10000", title, message],
        capture_output=True,
    )


def _send_gi_notification(title: str, message: str, url: str | None) -> None:
    import gi

    gi.require_version("Notify", "0.7")
    from gi.repository import GLib, Notify

    Notify.init("StockWatch")
    n = Notify.Notification.new(title, message, "dialog-information")
    n.set_urgency(Notify.Urgency.CRITICAL)

    if url:

        def on_action(_n, action, *_args):
            if action == "open":
                subprocess.Popen(["xdg-open", url])
            loop.quit()

        n.add_action("open", "Open Dashboard", on_action, None)

    n.show()

    loop = GLib.MainLoop()
    GLib.timeout_add_seconds(10, loop.quit)
    loop.run()


def send_email(
    smtp_server: str,
    smtp_port: int,
    smtp_user: str,
    smtp_pass: str,
    from_addr: str,
    to_addr: str,
    subject: str,
    body: str,
) -> None:
    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr

    try:
        with smtplib.SMTP(smtp_server, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        print(f"  📧 Email sent to {to_addr}")
    except Exception as e:
        print(f"  ⚠️  Email error: {e}")


def notify_summary(results: list[dict], config: dict) -> None:
    signals = [r for r in results if r["signal"] in ("buy", "sell")]

    if not signals:
        return

    has_new = any(r.get("_should_notify") for r in signals)
    if not has_new:
        return

    lines = []
    for r in results:
        pct = r.get("change_pct", 0)
        pct_str = f"{pct:+.2f}%" if pct != 0 else "  0.00%"
        price_str = _format_price(r["latest_close"])
        methods = r.get("methods", {})
        if methods:
            parts = " ".join(f"{k}:{v:+.1f}" for k, v in methods.items())
            lines.append(f"{r['ticker']:10s} {r['signal'].upper():5s} {r['direction']} {price_str:>8s} {pct_str}  [{parts}]")
        else:
            lines.append(f"{r['ticker']:10s} {r['signal'].upper():5s} {r['direction']} {price_str:>8s} {pct_str}")

    message = "\n".join(lines)
    signal_ticker = signals[0]["ticker"] if signals else ""
    url = YAHOO_URL.format(signal_ticker)

    notify = config.get("notifications", {})

    if notify.get("desktop", True):
        try:
            send_notification("StockWatch", message, url)
        except Exception as e:
            print(f"  ⚠️  Desktop notification failed: {e}")

    email = config.get("email", {})
    if email.get("enabled", False) and email.get("smtp_server") and email.get("smtp_user") and email.get("smtp_pass"):
        send_email(
            smtp_server=email["smtp_server"],
            smtp_port=email.get("smtp_port", 587),
            smtp_user=email["smtp_user"],
            smtp_pass=email["smtp_pass"],
            from_addr=email.get("from_addr", email["smtp_user"]),
            to_addr=email.get("to_addr", email["smtp_user"]),
            subject=f"StockWatch — {len(signals)} signal(s)",
            body=f"StockWatch Report\n\n{message}",
        )


def _format_price(price: float) -> str:
    if price == int(price):
        return f"{int(price):,}"
    return f"{price:,.2f}"
