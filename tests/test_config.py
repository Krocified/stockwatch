from core.config import Config


def test_config_reads_gmail_interval_and_token_from_env(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("watchlist:\n  - NVDA\nschedule:\n  interval_minutes: 60\n")

    monkeypatch.setenv("STOCKWATCH_EMAIL_ENABLED", "true")
    monkeypatch.setenv("GMAIL_CLIENT_ID", "cid")
    monkeypatch.setenv("GMAIL_CLIENT_SECRET", "csec")
    monkeypatch.setenv("GMAIL_REFRESH_TOKEN", "rtok")
    monkeypatch.setenv("STOCKWATCH_EMAIL_FROM", "me@gmail.com")
    monkeypatch.setenv("STOCKWATCH_EMAIL_TO", "me@gmail.com")
    monkeypatch.setenv("STOCKWATCH_INTERVAL_MINUTES", "1440")
    monkeypatch.setenv("STOCKWATCH_RUN_TOKEN", "secret-token")

    cfg = Config(path=cfg_file, load_env_file=False)
    raw = cfg.raw

    assert raw["gmail"] == {
        "enabled": True,
        "client_id": "cid",
        "client_secret": "csec",
        "refresh_token": "rtok",
        "from_addr": "me@gmail.com",
        "to_addr": "me@gmail.com",
    }
    assert raw["schedule"]["interval_minutes"] == 1440
    assert raw["run_token"] == "secret-token"
    assert "desktop" not in raw["notifications"]
