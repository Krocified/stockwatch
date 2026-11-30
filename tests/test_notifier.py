import pytest
from core.notifier import format_summary, notify_summary, send_failure_alert

SAMPLE_RESULTS = [
    {
        "ticker": "NVDA",
        "signal": "buy",
        "direction": "▲",
        "latest_close": 125.5,
        "change_pct": 2.34,
        "methods": {"Vote": 4.0, "Candle": 1.0, "Gradient": 2.5},
        "_should_notify": True,
    },
    {
        "ticker": "GOOGL",
        "signal": "hold",
        "direction": "▼",
        "latest_close": 170.0,
        "change_pct": -0.5,
        "methods": {"Vote": 0.0, "Candle": 0.0, "Gradient": -0.5},
        "_should_notify": False,
    },
]

GMAIL_CFG = {
    "gmail": {
        "enabled": True,
        "client_id": "cid",
        "client_secret": "csec",
        "refresh_token": "rtok",
        "from_addr": "me@gmail.com",
        "to_addr": "me@gmail.com",
    }
}


def test_notify_summary_sends_when_new_signal_present():
    calls = []
    sent = notify_summary(SAMPLE_RESULTS, GMAIL_CFG, sender=lambda **kw: calls.append(kw))
    assert sent is True
    assert len(calls) == 1
    assert calls[0]["subject"] == "StockWatch — 1 signal(s)"
    assert "NVDA" in calls[0]["body"]
    assert "Vote:+4.0" in calls[0]["body"]


def test_notify_summary_skips_when_no_new_signals():
    calls = []
    quiet = [{**r, "_should_notify": False} for r in SAMPLE_RESULTS]
    sent = notify_summary(quiet, GMAIL_CFG, sender=lambda **kw: calls.append(kw))
    assert sent is False
    assert calls == []


def test_notify_summary_propagates_sender_failure():
    def boom(**kw):
        raise RuntimeError("gmail down")

    with pytest.raises(RuntimeError, match="gmail down"):
        notify_summary(SAMPLE_RESULTS, GMAIL_CFG, sender=boom)


def test_notify_summary_raises_when_enabled_but_unconfigured():
    cfg = {"gmail": {**GMAIL_CFG["gmail"], "refresh_token": ""}}
    with pytest.raises(RuntimeError, match="Gmail is enabled but missing"):
        notify_summary(SAMPLE_RESULTS, cfg, sender=lambda **kw: None)


def test_send_failure_alert_sends_when_enabled():
    calls = []
    assert send_failure_alert("3 consecutive runs failed", GMAIL_CFG, sender=lambda **kw: calls.append(kw)) is True
    assert "fetch failure" in calls[0]["subject"].lower()
