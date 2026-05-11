import os
import subprocess

YAHOO_URL = "https://finance.yahoo.com/quote/{}"


def send_notification(title: str, message: str, url: str | None = None) -> None:
    try:
        _send_gi_notification(title, message, url)
    except Exception:
        _send_notify_send(title, message)


def _send_notify_send(title: str, message: str) -> None:
    subprocess.run(
        ["notify-send", "-u", "critical", "-t", 10000, title, message],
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


def send_whatsapp(phone: str, message: str) -> None:
    try:
        import pywhatkit as kit

        kit.sendwhatmsg_instantly(phone, message, wait_time=15, tab_close=True)
        print(f"  📱 WhatsApp sent to {phone}")
    except ImportError:
        print("  ⚠️  WhatsApp: pywhatkit not installed")
    except Exception as e:
        print(f"  ⚠️  WhatsApp error: {e}")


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
        lines.append(f"{r['ticker']:10s} {r['signal'].upper():5s} {r['direction']} {price_str:>8s} {pct_str}")

    message = "\n".join(lines)
    signal_ticker = signals[0]["ticker"] if signals else ""
    url = YAHOO_URL.format(signal_ticker)

    notify = config.get("notifications", {})

    if notify.get("desktop", True):
        send_notification("StockWatch", message, url)

    wa = config.get("whatsapp", {})
    if wa.get("enabled", False) and wa.get("phone"):
        wa_msg = f"StockWatch\n{message}"
        send_whatsapp(wa["phone"], wa_msg)


def _format_price(price: float) -> str:
    if price == int(price):
        return f"{int(price):,}"
    return f"{price:,.2f}"
