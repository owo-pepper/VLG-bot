"""
Back up the bot's database. Safe to run while the bot is running.

    python scripts/backup_db.py

Backups go to a `backups` folder next to the database; the newest 7 are kept.
"""
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import env_loader  # noqa: E402,F401  (loads .env and sets DB_PATH)

KEEP = 7


def main() -> None:
    source_path = os.path.abspath(os.environ["DB_PATH"])
    if not os.path.exists(source_path):
        raise SystemExit(f"No database found at {source_path}")

    folder = os.path.join(os.path.dirname(source_path), "backups")
    os.makedirs(folder, exist_ok=True)
    target_path = os.path.join(folder, f"bot-{datetime.now():%Y%m%d-%H%M%S}.db")

    source, target = sqlite3.connect(source_path), sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()

    backups = sorted(f for f in os.listdir(folder) if f.startswith("bot-") and f.endswith(".db"))
    for old in backups[:-KEEP]:
        os.remove(os.path.join(folder, old))
    print(f"Backup saved to {target_path}")


if __name__ == "__main__":
    main()
