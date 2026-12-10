from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time
from server.models import BannedIP, User
from settings import DB_PATH

TIME_MULTIPLIERS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

class PunishmentService:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)

    @staticmethod
    def parse_duration(raw_time: str) -> int | None:
        match = re.fullmatch(r"(\d+)([smhd])", raw_time.lower())
        if not match:
            return None
        return int(match.group(1)) * TIME_MULTIPLIERS[match.group(2)]

    @staticmethod
    def format_remaining(seconds_left: float) -> str:
        sec = max(0, int(seconds_left))
        days, rem = divmod(sec, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)
        parts = [
            f"{val}{unit}"
            for val, unit in ((days, "д"), (hours, "ч"), (minutes, "м"), (seconds, "с"))
            if val
        ]
        return " ".join(parts) or "0с"

    def get_user(self, username: str) -> tuple | None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            return conn.execute(
                f"SELECT id, username, role, last_ip, muted_until, mute_cause FROM {User.table_name} WHERE username = ?",
                (username,),
            ).fetchone()

    def check_ip_ban(self, ip: str) -> str | None:
        now = time.time()
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(f"DELETE FROM {BannedIP.table_name} WHERE banned_until <= ?", (now,))
                row = conn.execute(
                    f"SELECT banned_until, cause FROM {BannedIP.table_name} WHERE ip = ?",
                    (ip,),
                ).fetchone()
        if not row:
            return None
        return f"Ваш IP заблокирован. Осталось: {self.format_remaining(row[0] - now)}. Причина: {row[1]}"

    def check_mute(self, username: str) -> str | None:
        now = time.time()
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                row = conn.execute(
                    f"SELECT muted_until, mute_cause FROM {User.table_name} WHERE username = ?",
                    (username,),
                ).fetchone()
                if not row or not row[0]:
                    return None
                if row[0] > now:
                    return f"Вы в муте. Осталось: {self.format_remaining(row[0] - now)}. Причина: {row[1]}"
                conn.execute(
                    f"UPDATE {User.table_name} SET muted_until = 0, mute_cause = NULL WHERE username = ?",
                    (username,),
                )
        return None

    def set_mute(self, username: str, duration: int, cause: str) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(
                    f"UPDATE {User.table_name} SET muted_until = ?, mute_cause = ? WHERE username = ?",
                    (time.time() + duration, cause, username),
                )

    def remove_mute(self, username: str) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(
                    f"UPDATE {User.table_name} SET muted_until = 0, mute_cause = NULL WHERE username = ?",
                    (username,),
                )

    def set_ip_ban(self, ip: str, username: str, duration: int, cause: str) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(
                    f"""
                    INSERT INTO {BannedIP.table_name} (ip, username, banned_until, cause)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(ip) DO UPDATE SET
                        username = excluded.username,
                        banned_until = excluded.banned_until,
                        cause = excluded.cause
                    """,
                    (ip, username, time.time() + duration, cause),
                )
                conn.execute(f"UPDATE {User.table_name} SET session_token = NULL WHERE username = ?", (username,))

    def remove_ip_ban(self, username: str) -> bool:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                cur = conn.execute(f"DELETE FROM {BannedIP.table_name} WHERE username = ?", (username,))
                return cur.rowcount > 0

    def promote_to_mod(self, username: str) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(f"UPDATE {User.table_name} SET role = 1 WHERE username = ?", (username,))

    def delete_user(self, username: str) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(f"DELETE FROM {User.table_name} WHERE username = ?", (username,))

    def get_punishments_list(self) -> list[dict]:
        now = time.time()
        items: list[dict] = []
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(f"DELETE FROM {BannedIP.table_name} WHERE banned_until <= ?", (now,))
                conn.execute(
                    f"UPDATE {User.table_name} SET muted_until = 0, mute_cause = NULL WHERE muted_until <= ?",
                    (now,),
                )

            for uname, until, cause in conn.execute(
                f"SELECT username, muted_until, mute_cause FROM {User.table_name} WHERE muted_until > ?", (now,)
            ):
                items.append({
                    "type": "MUTE",
                    "username": uname,
                    "ip": "—",
                    "remaining": self.format_remaining(until - now),
                    "cause": cause or "Не указана",
                })

            for uname, ip, until, cause in conn.execute(
                f"SELECT username, ip, banned_until, cause FROM {BannedIP.table_name} WHERE banned_until > ?", (now,)
            ):
                items.append({
                    "type": "BAN (IP)",
                    "username": uname,
                    "ip": ip,
                    "remaining": self.format_remaining(until - now),
                    "cause": cause,
                })
        return items

class CommandHandler:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db = PunishmentService(db_path)

    def check_ip_ban(self, ip: str) -> str | None:
        return self.db.check_ip_ban(ip)

    def check_mute(self, username: str) -> str | None:
        return self.db.check_mute(username)

    def _validate_target(self, actor_role: int, target_name: str, protect_admin: bool = True) -> tuple | dict:
        target = self.db.get_user(target_name)
        if not target:
            return {"status": "error", "message": f"Пользователь '{target_name}' не найден."}
        if protect_admin and target[2] >= 2 and actor_role < 2:
            return {"status": "error", "message": "Модератор не может применить это к администратору."}
        return target

    def execute(self, actor_username: str, text: str) -> dict:
        parsed = re.match(r"^/(\w+)(?:\s+(.*))?$", text.strip())
        if not parsed:
            return {"status": "error", "message": "Неверный формат команды. Введите /help"}

        actor = self.db.get_user(actor_username)
        if not actor:
            return {"status": "error", "message": "Пользователь не найден."}

        actor_role = actor[2]
        cmd = parsed.group(1).lower()
        args = (parsed.group(2) or "").strip()

        match cmd:
            # --- Общие команды (role >= 0) ---
            case "help":
                return self._cmd_help(actor_role)

            # --- Команды модератора и админа (role >= 1) ---
            case "list" if actor_role >= 1:
                if args.lower() != "causes":
                    return {"status": "error", "message": "Используйте: /list causes"}
                return {"status": "ok", "action": "punishments_list", "items": self.db.get_punishments_list()}

            case "mute" if actor_role >= 1:
                return self._cmd_mute(actor_role, args)

            case "unmute" if actor_role >= 1:
                return self._cmd_unmute(args)

            case "ban" if actor_role >= 1:
                return self._cmd_ban(actor_role, args)

            case "unban" if actor_role >= 1:
                return self._cmd_unban(args)

            # --- Команды только админа (role >= 2) ---
            case "increase" if actor_role >= 2:
                return self._cmd_increase(args)

            case "delete" if actor_role >= 2:
                return self._cmd_delete(actor_username, args)

            # --- Отлов нехватки прав для известных команд ---
            case "list" | "mute" | "unmute" | "ban" | "unban" | "increase" | "delete":
                return {"status": "error", "message": "Недостаточно прав для выполнения этой команды."}

            case _:
                return {"status": "error", "message": f"Неизвестная команда '/{cmd}'. Введите /help."}

    def _cmd_help(self, role: int) -> dict:
        lines = ["/help - список доступных команд"]
        if role >= 1:
            lines.extend([
                "/mute <username> <time> <cause> (s/m/h/d)",
                "/unmute <username>",
                "/ban <username> <time> <cause> (s/m/h/d)",
                "/unban <username>",
                "/list causes - активные муты и баны",
            ])
        if role >= 2:
            lines.extend([
                "/increase <username> - повысить до модератора",
                "/delete <username> - удалить профиль из БД",
            ])
        return {"status": "ok", "action": "command_info", "message": "\n".join(lines)}

    def _cmd_mute(self, actor_role: int, args: str) -> dict:
        m = re.match(r"^(\S+)\s+(\d+[smhdSMHD])\s+(.+)$", args)
        if not m:
            return {"status": "error", "message": "Формат: /mute <username> <time(s/m/h/d)> <cause>"}

        target_name, raw_time, cause = m.group(1), m.group(2), m.group(3)
        duration = self.db.parse_duration(raw_time)
        if not duration:
            return {"status": "error", "message": "Некорректное время."}

        target = self._validate_target(actor_role, target_name)
        if isinstance(target, dict):
            return target

        self.db.set_mute(target_name, duration, cause)
        return {"status": "ok", "action": "command_info", "message": f"{target_name} замьючен на {raw_time}. Причина: {cause}"}

    def _cmd_unmute(self, args: str) -> dict:
        if not args:
            return {"status": "error", "message": "Формат: /unmute <username>"}
        if not self.db.get_user(args):
            return {"status": "error", "message": f"Пользователь '{args}' не найден."}
        self.db.remove_mute(args)
        return {"status": "ok", "action": "command_info", "message": f"С пользователя {args} снят мут."}

    def _cmd_ban(self, actor_role: int, args: str) -> dict:
        m = re.match(r"^(\S+)\s+(\d+[smhdSMHD])\s+(.+)$", args)
        if not m:
            return {"status": "error", "message": "Формат: /ban <username> <time(s/m/h/d)> <cause>"}

        target_name, raw_time, cause = m.group(1), m.group(2), m.group(3)
        duration = self.db.parse_duration(raw_time)
        if not duration:
            return {"status": "error", "message": "Некорректное время."}

        target = self._validate_target(actor_role, target_name)
        if isinstance(target, dict):
            return target

        target_ip = target[3]
        if not target_ip:
            return {"status": "error", "message": f"У '{target_name}' ещё не зафиксирован IP."}

        self.db.set_ip_ban(target_ip, target_name, duration, cause)
        return {
            "status": "ok",
            "action": "ban_executed",
            "banned_ip": target_ip,
            "message": f"{target_name} (IP: {target_ip}) забанен на {raw_time}. Причина: {cause}",
        }

    def _cmd_unban(self, args: str) -> dict:
        if not args:
            return {"status": "error", "message": "Формат: /unban <username>"}
        if not self.db.remove_ip_ban(args):
            return {"status": "error", "message": f"Активный бан для '{args}' не найден."}
        return {"status": "ok", "action": "command_info", "message": f"Пользователь {args} разбанен."}

    def _cmd_increase(self, args: str) -> dict:
        if not args:
            return {"status": "error", "message": "Формат: /increase <username>"}
        target = self.db.get_user(args)
        if not target:
            return {"status": "error", "message": f"Пользователь '{args}' не найден."}
        if target[2] >= 1:
            return {"status": "error", "message": f"{args} уже модератор или админ."}
        self.db.promote_to_mod(args)
        return {"status": "ok", "action": "command_info", "message": f"Пользователь {args} повышен до модератора."}

    def _cmd_delete(self, actor_username: str, args: str) -> dict:
        if not args:
            return {"status": "error", "message": "Формат: /delete <username>"}
        if args == actor_username:
            return {"status": "error", "message": "Нельзя удалить свой профиль."}
        if not self.db.get_user(args):
            return {"status": "error", "message": f"Пользователь '{args}' не найден."}
        self.db.delete_user(args)
        return {
            "status": "ok",
            "action": "delete_executed",
            "deleted_user": args,
            "message": f"Профиль {args} полностью удалён из БД.",
        }
