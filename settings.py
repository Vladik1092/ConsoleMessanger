import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "db.db"
CONFIG_PATH = BASE_DIR / "config.json"
MEDIA_DIR = BASE_DIR / "media"

HOST = os.getenv("CHAT_HOST", "127.0.0.1")
PORT = int(os.getenv("CHAT_PORT", "5555"))
ALLOWED_HOSTS = ["*"]