"""storage.py - small JSON values that must survive a restart (AFK list, idle channels)."""
import json
import os
import sqlite3
from contextlib import closing


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(os.environ.get("DB_PATH", "bot.db"))
    conn.execute("CREATE TABLE IF NOT EXISTS bot_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    return conn


def load(key: str) -> dict:
    """Return a saved dict with integer keys (Discord IDs), or an empty one."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT value FROM bot_state WHERE key=?", (key,)).fetchone()
    return {int(k): v for k, v in json.loads(row[0]).items()} if row else {}


def save(key: str, value: dict) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO bot_state (key, value) VALUES (?, ?)", (key, json.dumps(value)))
