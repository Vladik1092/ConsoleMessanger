from contextlib import closing
from pathlib import Path
import sqlite3
from settings import BASE_DIR, DB_PATH

MIGRATIONS_DIR = BASE_DIR / "migrations"


class BaseModel:
    table_name: str = ""
    fields: dict[str, str] = {}

    @classmethod
    def create_sql(cls) -> str:
        columns = ",\n    ".join(f"{col} {definition}" for col, definition in cls.fields.items())
        return f"CREATE TABLE IF NOT EXISTS {cls.table_name} (\n    {columns}\n);"


class User(BaseModel):
    table_name = "users"
    fields = {
        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
        "username": "TEXT NOT NULL UNIQUE",
        "password": "TEXT NOT NULL",
        "role": "INTEGER NOT NULL DEFAULT 0",
        "session_token": "TEXT",
        "last_ip": "TEXT",
        "muted_until": "REAL DEFAULT 0",
        "mute_cause": "TEXT",
    }

class BannedIP(BaseModel):
    table_name = "banned_ips"
    fields = {
        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
        "ip": "TEXT NOT NULL UNIQUE",
        "username": "TEXT NOT NULL",
        "banned_until": "REAL NOT NULL",
        "cause": "TEXT NOT NULL",
    }




class Message(BaseModel):
    table_name = "messages"
    fields = {
        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
        "username": "TEXT NOT NULL",
        "text": "TEXT DEFAULT ''",
        "image_name": "TEXT",
        "reply_to_id": "INTEGER",
        "created_at": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
    }

# Settings models.py

ALL_MODELS: list[type[BaseModel]] = [User, Message, BannedIP]


class MigrationManager:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)

    def makemigrations(self) -> Path:
        """Генерирует SQL-файл миграции на основе описанных моделей."""
        MIGRATIONS_DIR.mkdir(exist_ok=True)
        existing = sorted(MIGRATIONS_DIR.glob("0*.sql"))
        next_num = len(existing) + 1
        migration_file = MIGRATIONS_DIR / f"{next_num:04d}_auto.sql"

        sql_statements = [model.create_sql() for model in ALL_MODELS]
        migration_file.write_text("\n\n".join(sql_statements) + "\n", encoding="utf-8")
        return migration_file

    def migrate(self) -> None:
        """Применяет все миграции (или напрямую создаёт таблицы из моделей)."""
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                sql_files = sorted(MIGRATIONS_DIR.glob("0*.sql")) if MIGRATIONS_DIR.exists() else []
                if sql_files:
                    for sql_file in sql_files:
                        conn.executescript(sql_file.read_text(encoding="utf-8"))
                else:
                    for model in ALL_MODELS:
                        conn.execute(model.create_sql())

    def reset_db(self) -> None:
        """Удаляет все таблицы моделей и накатывает их заново."""
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                for model in reversed(ALL_MODELS):
                    conn.execute(f"DROP TABLE IF EXISTS {model.table_name}")
        self.migrate()
