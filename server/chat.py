from contextlib import closing
from pathlib import Path
import re
import sqlite3
from settings import DB_PATH


class ChatManager:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)

    def send_message(
        self,
        username: str,
        text: str = "",
        image_name: str | None = None,
        reply_to_id: int | None = None,
    ) -> dict:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO messages (username, text, image_name, reply_to_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (username, text, image_name, reply_to_id),
                )
                msg_id = cursor.lastrowid

                row = conn.execute(
                    """
                    SELECT m.id, m.username, m.text, m.image_name,
                           strftime('%H:%M', m.created_at, 'localtime'),
                           r.username, r.text
                    FROM messages m
                    LEFT JOIN messages r ON m.reply_to_id = r.id
                    WHERE m.id = ?
                    """,
                    (msg_id,),
                ).fetchone()

        return self._format_row(row)

    def edit_message(self, msg_id: int, username: str, new_text: str) -> dict | None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                cur = conn.execute(
                    "UPDATE messages SET text = ? WHERE id = ? AND username = ?",
                    (new_text, msg_id, username),
                )
                if cur.rowcount == 0:
                    return None

                row = conn.execute(
                    """
                    SELECT m.id, m.username, m.text, m.image_name,
                           strftime('%H:%M', m.created_at, 'localtime'),
                           r.username, r.text
                    FROM messages m
                    LEFT JOIN messages r ON m.reply_to_id = r.id
                    WHERE m.id = ?
                    """,
                    (msg_id,),
                ).fetchone()
        return self._format_row(row) if row else None

    def get_history(self, limit: int = 100) -> list[dict]:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT m.id, m.username, m.text, m.image_name,
                           strftime('%H:%M', m.created_at, 'localtime'),
                           r.username, r.text
                    FROM messages m
                    LEFT JOIN messages r ON m.reply_to_id = r.id
                    ORDER BY m.id DESC
                    LIMIT ?
                )
                ORDER BY 1 ASC
                """,
                (limit,),
            ).fetchall()

        return [self._format_row(row) for row in rows]

    @staticmethod
    def _format_row(row: tuple) -> dict:
        return {
            "id": row[0],
            "username": row[1],
            "text": row[2],
            "image_name": row[3],
            "time": row[4],
            "reply_author": row[5],
            "reply_text": row[6],
        }


def show_history(chat: ChatManager) -> None:
    print("\n--- История чата (введите /help для списка команд) ---")
    messages = chat.get_history()
    if not messages:
        print("Сообщений пока нет. Напишите первым!")
    else:
        for author, text, time_str in messages:
            print(f"[{time_str}] {author}: {text}")
    print("-" * 53)


def handle_command(raw_input: str, chat: ChatManager) -> bool:
    match = re.match(r"^/(\w+)(?:\s+(.*))?$", raw_input)
    if not match:
        print("Некорректный формат команды. Введите /help.")
        return True

    cmd = match.group(1).lower()
    arg = match.group(2)  # Текст после команды (понадобится для /ban, /nick и т.д.)

    match cmd:
        case "exit" | "quit" | "back":
            print("Выход в главное меню...")
            return False
        case "clear" | "refresh":
            show_history(chat)
        case "help":
            print(
                "Доступные команды в чате:\n"
                "  /help    — показать список команд\n"
                "  /refresh — обновить историю сообщений\n"
                "  /exit    — вернуться в главное меню"
            )
        case _:
            print(f"Неизвестная команда '/{cmd}'. Введите /help.")

    return True


def run_chat(username: str | None) -> None:
    sender = username or "Anonymous"
    chat = ChatManager()
    show_history(chat)

    while True:
        text = input(f"{sender} > ").strip()
        if not text:
            continue

        # Проверяем через re, начинается ли ввод со слэша '/'
        if re.match(r"^/", text):
            if not handle_command(text, chat):
                break
            continue

        # Обычное сообщение — записываем в БД и выводим в консоль
        chat.send_message(sender, text)
        print(f"[Отправлено] {sender}: {text}")
