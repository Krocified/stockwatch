import pandas as pd
import pytest
from core.fetcher import fetch_data


def test_fetch_data_retries_then_succeeds(monkeypatch):
    calls = []
    sleeps = []

    class FakeTicker:
        def __init__(self, ticker):
            self.ticker = ticker

        def history(self, period, interval, timeout):
            calls.append((period, interval, timeout))
            if len(calls) < 3:
                raise RuntimeError("transient network failure")
            return pd.DataFrame({"Close": [100.0], "Volume": [1000]})

    monkeypatch.setattr("core.fetcher.yf.Ticker", FakeTicker)
    monkeypatch.setattr("core.fetcher.time.sleep", lambda s: sleeps.append(s))

    df = fetch_data("NVDA", retries=2, timeout=30.0, backoff_base=1.0)
    assert not df.empty
    assert len(calls) == 3
    assert calls[0][2] == 30.0
    assert sleeps == [1.0, 2.0]


def test_fetch_data_raises_after_exhausting_retries(monkeypatch):
    class AlwaysFailTicker:
        def __init__(self, ticker):
            pass

        def history(self, period, interval, timeout):
            return pd.DataFrame()

    monkeypatch.setattr("core.fetcher.yf.Ticker", AlwaysFailTicker)
    monkeypatch.setattr("core.fetcher.time.sleep", lambda s: None)

    with pytest.raises(ValueError, match="No data found"):
        fetch_data("BAD", retries=2)
