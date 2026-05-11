from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"


class Config:
    def __init__(self, path: Path = DEFAULT_CONFIG_PATH):
        with open(path) as f:
            self._data = yaml.safe_load(f)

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
    def notifications(self) -> dict:
        return self._data.get("notifications", {})

    @property
    def schedule(self) -> dict:
        return self._data.get("schedule", {})
