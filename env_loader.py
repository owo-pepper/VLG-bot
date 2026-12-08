"""
env_loader.py - reads a local `.env` file and fixes the database location.

Import this first in bot.py: other modules read these settings when imported.
Variables already set in the environment (e.g. by a host) are never overwritten.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_env_file(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().removeprefix("export ").strip()
            value = value.strip()
            if value[:1] in ("'", '"') and value.find(value[0], 1) != -1:
                value = value[1:value.find(value[0], 1)]
            else:
                value = value.split(" #", 1)[0].strip()
            if key and value:
                os.environ.setdefault(key, value)


load_env_file(os.path.join(BASE_DIR, ".env"))

# Keep the database next to the code, whichever folder the bot is started from.
os.environ["DB_PATH"] = (
    os.environ.get("DB_PATH") or os.environ.get("BOT_DB_PATH") or os.path.join(BASE_DIR, "bot.db")
)
_db_folder = os.path.dirname(os.environ["DB_PATH"])
if _db_folder:
    os.makedirs(_db_folder, exist_ok=True)
