from datetime import datetime, time
from zoneinfo import ZoneInfo


def is_market_hours(
    tz_str: str = "Asia/Jakarta",
    open_time: str = "09:00",
    close_time: str = "16:00",
) -> bool:
    try:
        now = datetime.now(ZoneInfo(tz_str))
    except Exception:
        now = datetime.now()

    if now.weekday() >= 5:
        return False

    return time.fromisoformat(open_time) <= now.time() <= time.fromisoformat(close_time)
