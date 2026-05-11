import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "alerts.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            signal TEXT NOT NULL,
            score INTEGER NOT NULL,
            notified_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    return conn


def was_notified_recently(ticker: str, cooldown_hours: int = 24) -> bool:
    conn = get_connection()
    cutoff = datetime.now() - timedelta(hours=cooldown_hours)
    cursor = conn.execute(
        "SELECT COUNT(*) FROM alerts WHERE ticker = ? AND notified_at > ?",
        (ticker, cutoff.isoformat()),
    )
    count = cursor.fetchone()[0]
    conn.close()
    return count > 0


def log_alert(ticker: str, signal: str, score: int) -> None:
    conn = get_connection()
    conn.execute(
        "INSERT INTO alerts (ticker, signal, score) VALUES (?, ?, ?)",
        (ticker, signal, score),
    )
    conn.commit()
    conn.close()
