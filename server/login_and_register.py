from contextlib import closing
import hashlib
import sqlite3
from pathlib import Path
from settings import DB_PATH
import secrets

class AuthManager:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)

    def init_db(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password TEXT NOT NULL,
                    role INTEGER NOT NULL DEFAULT 0
                )
                """)

    def reset_db(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("DROP TABLE IF EXISTS users")
        self.init_db()

    @staticmethod
    def _hash_password(password: str) -> str:
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    def register(self, username: str, password: str) -> bool:
        if not username or not password:
            return False

        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                with conn:
                    conn.execute(
                        "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                        (username, self._hash_password(password), 0)
                    )
            print("Регистрация прошла успешно!")
            return True
        except sqlite3.IntegrityError:
            print("Ошибка: пользователь с таким именем уже существует.")
            return False

    def login(self, username: str, password: str) -> bool:
        if not username or not password:
            return False
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.execute(
                "SELECT username, role FROM users WHERE username = ? AND password = ?",
                (username, self._hash_password(password))
            )
            user = cursor.fetchone()

        if user:
            print(f"Вход выполнен! Добро пожаловать, {user[0]}!")
            return True

        print("Неверный логин или пароль.")
        return False

    def create_session(self, username: str) -> str:
        token = secrets.token_hex(32)
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    "UPDATE users SET session_token = ? WHERE username = ?",
                    (token, username),
                )
        return token

    def get_user_by_token(self, token: str | None) -> str | None:
        if not token:
            return None
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.execute(
                "SELECT username FROM users WHERE session_token = ?",
                (token,),
            )
            row = cursor.fetchone()
        return row[0] if row else None

    def change_password(self, username: str, old_password: str, new_password: str) -> bool:
        if not old_password or not new_password:
            return False
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                cur = conn.execute(
                    "UPDATE users SET password = ? WHERE username = ? AND password = ?",
                    (self._hash_password(new_password), username, self._hash_password(old_password)),
                )
                return cur.rowcount > 0

    def delete_account(self, username: str, password: str) -> bool:
        if not password:
            return False
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                cur = conn.execute(
                    "DELETE FROM users WHERE username = ? AND password = ?",
                    (username, self._hash_password(password)),
                )
                return cur.rowcount > 0
