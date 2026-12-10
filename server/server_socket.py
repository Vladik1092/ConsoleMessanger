import base64
from contextlib import closing
from datetime import datetime
import json
import re
import socket
import sqlite3
import threading
import uuid
from server.chat import ChatManager
from server.commands import CommandHandler
from server.login_and_register import AuthManager
from settings import HOST, MEDIA_DIR, PORT


class ChatSocketServer:
    def __init__(self, host: str = HOST, port: int = PORT):
        self.host = host
        self.port = port
        self.auth = AuthManager()
        self.chat = ChatManager()
        self.commands = CommandHandler()
        self.clients: set[socket.socket] = set()
        self.client_ips: dict[socket.socket, str] = {}
        self.clients_lock = threading.Lock()
        MEDIA_DIR.mkdir(exist_ok=True)

    @staticmethod
    def _encode_image(image_name: str | None) -> str | None:
        if not image_name:
            return None
        path = MEDIA_DIR / image_name
        if path.exists():
            return base64.b64encode(path.read_bytes()).decode("ascii")
        return None

    def send_json(self, conn: socket.socket, payload: dict) -> None:
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        conn.sendall(data)

    def _save_user_ip(self, username: str, ip: str) -> None:
        with closing(sqlite3.connect(self.auth.db_path, timeout=15.0)) as conn:
            with conn:
                conn.execute(
                    "UPDATE users SET last_ip = ? WHERE username = ?",
                    (ip, username),
                )

    def _kick_ip(self, target_ip: str, reason: str) -> None:
        with self.clients_lock:
            to_kick = [sock for sock, ip in self.client_ips.items() if ip == target_ip]

        for sock in to_kick:
            try:
                self.send_json(sock, {"status": "error", "action": "banned", "message": reason})
                sock.close()
            except OSError:
                pass

    def broadcast(self, payload: dict) -> None:
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        with self.clients_lock:
            dead_clients = []
            for client in self.clients:
                try:
                    client.sendall(data)
                except OSError:
                    dead_clients.append(client)
            for dead in dead_clients:
                self.clients.discard(dead)
                self.client_ips.pop(dead, None)

    def handle_client(self, conn: socket.socket, addr: tuple[str, int]) -> None:
        client_ip = addr[0]
        ban_reason = self.commands.check_ip_ban(client_ip)
        if ban_reason:
            self.send_json(conn, {"status": "error", "action": "banned", "message": ban_reason})
            conn.close()
            return

        print(f"[+] Подключился клиент: {addr}")
        with self.clients_lock:
            self.clients.add(conn)
            self.client_ips[conn] = client_ip

        try:
            reader = conn.makefile("r", encoding="utf-8")
            for line in reader:
                line = line.strip()
                if not line:
                    continue

                try:
                    request = json.loads(line)
                except json.JSONDecodeError:
                    self.send_json(conn, {"status": "error", "message": "Invalid JSON"})
                    continue

                try:
                    response = self.process_request(request, client_ip)
                except Exception as e:
                    print(f"[!] Ошибка от {addr}: {e}")
                    response = {"status": "error", "message": f"Ошибка сервера: {e}"}

                if response is not None:
                    self.send_json(conn, response)

        except OSError:
            pass
        finally:
            with self.clients_lock:
                self.clients.discard(conn)
                self.client_ips.pop(conn, None)
            conn.close()
            print(f"[-] Отключился клиент: {addr}")

    def process_request(self, req: dict, client_ip: str) -> dict | None:
        action = req.get("action")

        match action:
            case "register":
                username = req.get("username", "").strip()
                password = req.get("password", "").strip()
                if self.auth.register(username, password):
                    token = self.auth.create_session(username)
                    self._save_user_ip(username, client_ip)
                    return {"status": "ok", "action": "auth", "username": username, "token": token}
                return {"status": "error", "message": "Логин уже занят или некорректен"}

            case "login":
                username = req.get("username", "").strip()
                password = req.get("password", "").strip()
                if self.auth.login(username, password):
                    token = self.auth.create_session(username)
                    self._save_user_ip(username, client_ip)
                    return {"status": "ok", "action": "auth", "username": username, "token": token}
                return {"status": "error", "message": "Неверный логин или пароль"}

            case "auth_token":
                token = req.get("token")
                username = self.auth.get_user_by_token(token)
                if username:
                    self._save_user_ip(username, client_ip)
                    return {"status": "ok", "action": "auth", "username": username, "token": token}
                return {"status": "error", "message": "Сессия устарела"}

            case "history":
                username = self.auth.get_user_by_token(req.get("token"))
                if not username:
                    return {"status": "error", "message": "Не авторизован"}
                messages = self.chat.get_history(limit=100)
                for msg in messages:
                    msg["image_b64"] = self._encode_image(msg["image_name"])
                return {"status": "ok", "action": "history", "messages": messages}

            case "send":
                username = self.auth.get_user_by_token(req.get("token"))
                if not username:
                    return {"status": "error", "message": "Не авторизован"}

                text = req.get("text", "").strip()
                image_b64 = req.get("image_b64")
                reply_to_id = req.get("reply_to_id")

                # Перехват команд через '/' до отправки в общий чат
                if text and re.match(r"^/", text):
                    res = self.commands.execute(username, text)
                    if res.get("action") == "ban_executed":
                        self._kick_ip(res["banned_ip"], res["message"])
                    return res

                # Проверка на активный мут
                mute_reason = self.commands.check_mute(username)
                if mute_reason:
                    return {"status": "error", "message": mute_reason}

                if not text and not image_b64:
                    return None

                image_name = None
                if image_b64:
                    image_name = f"{uuid.uuid4().hex}.png"
                    (MEDIA_DIR / image_name).write_bytes(base64.b64decode(image_b64))

                msg_data = self.chat.send_message(
                    username=username,
                    text=text,
                    image_name=image_name,
                    reply_to_id=reply_to_id,
                )
                msg_data["type"] = "new_message"
                msg_data["image_b64"] = image_b64
                self.broadcast(msg_data)
                return None
            case "edit_message":
                username = self.auth.get_user_by_token(req.get("token"))
                if not username:
                    return {"status": "error", "message": "Не авторизован"}

                msg_id = req.get("msg_id")
                new_text = req.get("new_text", "").strip()
                if not msg_id or not new_text:
                    return {"status": "error", "message": "Текст сообщения не может быть пустым"}

                updated = self.chat.edit_message(msg_id, username, new_text)
                if not updated:
                    return {"status": "error", "message": "Нельзя редактировать чужое или несуществующее сообщение"}

                # Рассылаем всем клиентам событие обновления истории/сообщения
                self.broadcast({"type": "message_edited", "msg_id": msg_id, "new_text": new_text})
                return None

            case "change_password":
                username = self.auth.get_user_by_token(req.get("token"))
                if not username:
                    return {"status": "error", "message": "Не авторизован"}

                old_pass = req.get("old_password", "").strip()
                new_pass = req.get("new_password", "").strip()
                if self.auth.change_password(username, old_pass, new_pass):
                    return {"status": "ok", "action": "command_info", "message": "Пароль успешно изменён!"}
                return {"status": "error", "message": "Неверный текущий пароль или пустой новый пароль"}

            case "delete_self":
                username = self.auth.get_user_by_token(req.get("token"))
                if not username:
                    return {"status": "error", "message": "Не авторизован"}

                password = req.get("password", "").strip()
                if self.auth.delete_account(username, password):
                    return {"status": "ok", "action": "account_deleted", "message": "Ваш профиль удалён."}
                return {"status": "error", "message": "Неверный пароль — удаление отменено"}

            case _:
                return {"status": "error", "message": "Unknown action"}

    def start(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
            server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_sock.bind((self.host, self.port))
            server_sock.listen()
            print(f"Сервер запущен на {self.host}:{self.port}...")

            while True:
                conn, addr = server_sock.accept()
                thread = threading.Thread(target=self.handle_client, args=(conn, addr), daemon=True)
                thread.start()


def run_server() -> None:
    server = ChatSocketServer()
    server.start()
