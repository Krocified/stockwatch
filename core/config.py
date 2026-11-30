import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"


class Config:
    def __init__(self, path: Path = DEFAULT_CONFIG_PATH, load_env_file: bool = True):
        if load_env_file:
            load_dotenv(Path(__file__).parent.parent / ".env")
        with open(path) as f:
            self._data = yaml.safe_load(f) or {}

    @property
    def raw(self) -> dict:
        data = dict(self._data)
        data["notifications"] = self.notifications
        data["gmail"] = self.gmail
        data["market_hours"] = self.market_hours
        data["multi_timeframe"] = self.multi_timeframe
        data["schedule"] = self.schedule
        data["run_token"] = self.run_token
        return data

    @property
    def watchlist(self) -> list[str]:
        return self._data.get("watchlist", [])

    @property
    def analysis(self) -> dict:
        return self._data.get("analysis", {})

    @property
    def scoring(self) -> dict:
        return self._data.get("scoring", {})

    @property
    def schedule(self) -> dict:
        default = self._data.get("schedule", {}).get("interval_minutes", 60)
        return {
            "interval_minutes": int(os.getenv("STOCKWATCH_INTERVAL_MINUTES", str(default))),
        }

    @property
    def run_token(self) -> str:
        return os.getenv("STOCKWATCH_RUN_TOKEN", "")

    @property
    def notifications(self) -> dict:
        return {
            "cooldown_hours": int(
                os.getenv(
                    "STOCKWATCH_COOLDOWN_HOURS",
                    str(self._data.get("notifications", {}).get("cooldown_hours", 24)),
                )
            ),
        }

    @property
    def gmail(self) -> dict:
        from_addr = os.getenv("STOCKWATCH_EMAIL_FROM", "")
        return {
            "enabled": self._env_bool("STOCKWATCH_EMAIL_ENABLED", False),
            "client_id": os.getenv("GMAIL_CLIENT_ID", ""),
            "client_secret": os.getenv("GMAIL_CLIENT_SECRET", ""),
            "refresh_token": os.getenv("GMAIL_REFRESH_TOKEN", ""),
            "from_addr": from_addr,
            "to_addr": os.getenv("STOCKWATCH_EMAIL_TO", "") or from_addr,
        }

    @property
    def market_hours(self) -> dict:
        return {
            "enabled": self._env_bool("STOCKWATCH_MARKET_HOURS_ENABLED", False),
            "timezone": os.getenv("STOCKWATCH_MARKET_TIMEZONE", "Asia/Jakarta"),
            "open_time": os.getenv("STOCKWATCH_MARKET_OPEN", "09:00"),
            "close_time": os.getenv("STOCKWATCH_MARKET_CLOSE", "16:00"),
        }

    @property
    def multi_timeframe(self) -> dict:
        return {
            "enabled": self._env_bool("STOCKWATCH_MULTI_TIMEFRAME_ENABLED", False),
            "hourly_period": os.getenv("STOCKWATCH_HOURLY_PERIOD", "1mo"),
            "hourly_weight": float(os.getenv("STOCKWATCH_HOURLY_WEIGHT", "0.5")),
        }

    @staticmethod
    def _env_bool(key: str, default: bool) -> bool:
        val = os.getenv(key)
        if val is None:
            return default
        return val.lower() in ("true", "1", "yes")
