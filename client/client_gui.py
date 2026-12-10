import base64
from io import BytesIO
import json
from pathlib import Path
import socket
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
from settings import CONFIG_PATH, HOST, PORT

# Палитра: глубокий тёмно-зелёный / изумрудный
BG_MAIN = "#0d1b15"       # Основной фон окна
BG_PANEL = "#132a20"      # Фон шапки, карточек и поля ввода
BG_CHAT = "#09140f"       # Фон области переписки
ACCENT = "#1f8a5b"        # Изумрудная кнопка
ACCENT_HOVER = "#28a870"  # Цвет кнопки при наведении
TEXT_LIGHT = "#e6f4ed"    # Основной светлый текст
TEXT_MUTED = "#7ca693"    # Второстепенный текст (время, подписи)
BORDER_COLOR = "#1e4233"  # Тонкие рамки


class ChatClientApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("ConsoleMessanger")
        self.root.geometry("560x640")
        self.root.minsize(420, 480)
        self.root.configure(bg=BG_MAIN)

        self._setup_styles()

        self.sock: socket.socket | None = None
        self.username: str | None = None
        self.token: str | None = self._load_token()

        self.reply_to_id: int | None = None
        self._images_ref: list[ImageTk.PhotoImage] = []

        self._connect_to_server()
        self._build_auth_ui()



        if self.token:
            self._send_json({"action": "auth_token", "token": self.token})

    def _open_punishments_page(self, items: list[dict]) -> None:
        win = tk.Toplevel(self.root)
        win.title("Список мутов и банов (/list causes)")
        win.geometry("680x380")
        win.configure(bg=BG_MAIN)

        style = ttk.Style()
        style.configure(
            "Dark.Treeview",
            background=BG_CHAT,
            foreground=TEXT_LIGHT,
            fieldbackground=BG_CHAT,
            rowheight=28,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Dark.Treeview.Heading",
            background=BG_PANEL,
            foreground="#38d38c",
            font=("Segoe UI", 10, "bold"),
        )

        header = ttk.Frame(win, style="Panel.TFrame", padding=(14, 10))
        header.pack(fill="x")
        ttk.Label(header, text="Активные блокировки и муты", style="Header.TLabel").pack(side="left")
        ttk.Button(header, text="Закрыть", style="Secondary.TButton", command=win.destroy).pack(side="right")

        columns = ("type", "username", "ip", "remaining", "cause")
        tree = ttk.Treeview(win, columns=columns, show="headings", style="Dark.Treeview")
        tree.heading("type", text="Тип")
        tree.heading("username", text="Пользователь")
        tree.heading("ip", text="IP")
        tree.heading("remaining", text="Осталось")
        tree.heading("cause", text="Причина")

        tree.column("type", width=85, anchor="center")
        tree.column("username", width=130)
        tree.column("ip", width=115, anchor="center")
        tree.column("remaining", width=105, anchor="center")
        tree.column("cause", width=220)

        for item in items:
            tree.insert("", "end", values=(
                item["type"],
                item["username"],
                item["ip"],
                item["remaining"],
                item["cause"],
            ))

        tree.pack(fill="both", expand=True, padx=12, pady=12)

    def _setup_styles(self) -> None:
        style = ttk.Style()
        # Тема 'clam' позволяет полностью переопределять фоны и цвета в Windows
        style.theme_use("clam")
        style.configure(
            "Reply.TLabel",
            background="#19382b",
            foreground="#8fe3bc",
            font=("Segoe UI", 9, "italic"),
            padding=(8, 4),
        )

        style.configure("Main.TFrame", background=BG_MAIN)
        style.configure("Panel.TFrame", background=BG_PANEL)

        style.configure(
            "Title.TLabel",
            background=BG_PANEL,
            foreground=TEXT_LIGHT,
            font=("Segoe UI", 16, "bold"),
        )
        style.configure(
            "Header.TLabel",
            background=BG_PANEL,
            foreground=TEXT_LIGHT,
            font=("Segoe UI", 11, "bold"),
        )
        style.configure(
            "Field.TLabel",
            background=BG_PANEL,
            foreground=TEXT_MUTED,
            font=("Segoe UI", 10),
        )

        # Современные тёмные поля ввода
        style.configure(
            "Dark.TEntry",
            fieldbackground=BG_CHAT,
            foreground=TEXT_LIGHT,
            insertcolor=TEXT_LIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=ACCENT,
            darkcolor=BORDER_COLOR,
            padding=(10, 8),
        )

        # Основная акцентная кнопка
        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground=TEXT_LIGHT,
            borderwidth=0,
            focusthickness=0,
            font=("Segoe UI", 10, "bold"),
            padding=(14, 8),
        )
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_HOVER), ("pressed", "#166643")],
        )

        # Второстепенная кнопка (Регистрация / Выйти)
        style.configure(
            "Secondary.TButton",
            background=BG_MAIN,
            foreground=TEXT_MUTED,
            bordercolor=BORDER_COLOR,
            borderwidth=1,
            font=("Segoe UI", 10),
            padding=(12, 7),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", BORDER_COLOR)],
            foreground=[("active", TEXT_LIGHT)],
        )

        # Тёмный скроллбар
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BG_PANEL,
            troughcolor=BG_CHAT,
            bordercolor=BG_CHAT,
            arrowcolor=TEXT_MUTED,
        )

    def _load_token(self) -> str | None:
        if Path(CONFIG_PATH).exists():
            data = json.loads(Path(CONFIG_PATH).read_text(encoding="utf-8"))
            return data.get("session_token")
        return None

    def _save_token(self, token: str | None) -> None:
        Path(CONFIG_PATH).write_text(
            json.dumps({"session_token": token}, indent=4, ensure_ascii=False),
            encoding="utf-8",
        )

    def _connect_to_server(self) -> None:
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((HOST, PORT))
            threading.Thread(target=self._listen_server, daemon=True).start()
        except OSError as e:
            messagebox.showerror("Ошибка подключения", f"Сервер недоступен ({HOST}:{PORT}):\n{e}")
            self.root.destroy()

    def _send_json(self, payload: dict) -> None:
        if self.sock:
            data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.sock.sendall(data)

    def _listen_server(self) -> None:
        if not self.sock:
            return
        try:
            reader = self.sock.makefile("r", encoding="utf-8")
            for line in reader:
                if not line.strip():
                    continue
                msg = json.loads(line)
                self.root.after(0, self._handle_server_message, msg)
        except OSError:
            pass

    def _handle_server_message(self, msg: dict) -> None:
        if msg.get("status") == "error":
            messagebox.showwarning("Внимание", msg.get("message", "Ошибка"))
            return

        if msg.get("action") == "auth":
            self.username = msg["username"]
            self.token = msg["token"]
            self._save_token(self.token)
            self._build_chat_ui()
            self._send_json({"action": "history", "token": self.token})

        elif msg.get("action") == "history":
            for item in msg.get("messages", []):
                self._append_message(item)

        elif msg.get("type") == "new_message":
            self._append_message(msg)

        elif msg.get("action") == "command_info":
            messagebox.showinfo("Команда выполнена", msg.get("message", ""))

        elif msg.get("action") == "punishments_list":
            self._open_punishments_page(msg.get("items", []))

        elif msg.get("action") == "account_deleted":
            messagebox.showinfo("Готово", msg.get("message", "Профиль удалён"))
            self._logout()

        elif msg.get("type") == "message_edited":
            # Очищаем окно чата и подтягиваем обновлённую историю с изменённым текстом
            self.chat_box.config(state="normal")
            self.chat_box.delete("1.0", "end")
            self.chat_box.config(state="disabled")
            self._send_json({"action": "history", "token": self.token})

    def _set_reply(self, msg_id: int, author: str, preview: str) -> None:
        self.reply_to_id = msg_id
        short_text = (preview[:35] + "...") if len(preview) > 35 else (preview or "[Фото]")
        self.reply_label.config(text=f"↪ Ответ для {author}: {short_text}")
        self.reply_bar.pack(side="bottom", fill="x", before=self.chat_box.master)
        self.msg_entry.focus()

    def _cancel_reply(self) -> None:
        self.reply_to_id = None
        self.reply_bar.pack_forget()

    def _pick_and_send_image(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Выберите изображение",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.gif")],
        )
        if not file_path:
            return

        # Сжимаем картинку через Pillow до 320x320 и конвертируем в PNG
        with Image.open(file_path) as img:
            img = img.convert("RGBA")
            img.thumbnail((320, 320))
            buf = BytesIO()
            img.save(buf, format="PNG")
            image_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        caption = self.msg_entry.get().strip()
        self.msg_entry.delete(0, "end")

        self._send_json({
            "action": "send",
            "token": self.token,
            "text": caption,
            "image_b64": image_b64,
            "reply_to_id": self.reply_to_id,
        })
        self._cancel_reply()
    def _append_message(self, msg: dict) -> None:
        if not hasattr(self, "chat_box"):
            return

        self.chat_box.config(state="normal")
        msg_id = msg["id"]
        author = msg["username"]
        text = msg.get("text", "")
        time_str = msg.get("time", "")
        image_b64 = msg.get("image_b64")
        reply_author = msg.get("reply_author")
        reply_text = msg.get("reply_text")

        # Делаем каждое сообщение кликабельным для ответа
        tag_name = f"msg_{msg_id}"
        self.chat_box.tag_bind(tag_name, "<Button-1>", lambda _, i=msg_id, a=author, t=text: self._set_reply(i, a, t))

        # Если это ответ на другое сообщение — рисуем цитату сверху
        if reply_author:
            quote = (reply_text[:45] + "...") if reply_text and len(reply_text) > 45 else (reply_text or "[Фото]")
            self.chat_box.insert("end", f"    ┌ ↪ {reply_author}: {quote}\n", ("time", tag_name))

        author_tag = "self_author" if author == self.username else "author"
        self.chat_box.insert("end", f"[{time_str}] ", ("time", tag_name))
        self.chat_box.insert("end", f"{author}: ", (author_tag, tag_name))

        if text:
            self.chat_box.insert("end", f"{text}\n", ("body", tag_name))
        else:
            self.chat_box.insert("end", "\n", tag_name)

        if author == self.username and text:
            self.chat_box.tag_bind(
                tag_name,
                "<Double-Button-1>",
                lambda _, i=msg_id, t=text: self._prompt_edit_message(i, t),
            )

        # Если прикреплена картинка — декодируем через Pillow и вставляем в чат
        if image_b64:
            raw_bytes = base64.b64decode(image_b64)
            pil_img = Image.open(BytesIO(raw_bytes))
            tk_img = ImageTk.PhotoImage(pil_img)
            self._images_ref.append(tk_img)  # Обязательно сохраняем ссылку!
            self.chat_box.insert("end", "    ", tag_name)
            self.chat_box.image_create("end", image=tk_img)
            self.chat_box.insert("end", "\n", tag_name)

        self.chat_box.see("end")
        self.chat_box.config(state="disabled")

    def _clear_window(self) -> None:
        for widget in self.root.winfo_children():
            widget.destroy()

    def _build_auth_ui(self) -> None:
        self._clear_window()
        wrapper = ttk.Frame(self.root, style="Main.TFrame")
        wrapper.pack(fill="both", expand=True)

        card = ttk.Frame(wrapper, style="Panel.TFrame", padding=(30, 30))
        card.place(relx=0.5, rely=0.5, anchor="center", width=340)

        ttk.Label(card, text="ConsoleMessanger", style="Title.TLabel").pack(pady=(0, 20))

        ttk.Label(card, text="Логин", style="Field.TLabel").pack(anchor="w")
        user_entry = ttk.Entry(card, style="Dark.TEntry", font=("Segoe UI", 11))
        user_entry.pack(fill="x", pady=(4, 14))
        user_entry.focus()

        ttk.Label(card, text="Пароль", style="Field.TLabel").pack(anchor="w")
        pass_entry = ttk.Entry(card, style="Dark.TEntry", show="•", font=("Segoe UI", 11))
        pass_entry.pack(fill="x", pady=(4, 22))

        def submit(action: str) -> None:
            username = user_entry.get().strip()
            password = pass_entry.get().strip()
            if not username or not password:
                messagebox.showwarning("Внимание", "Введите логин и пароль!")
                return

            self._send_json({
                "action": action,
                "username": username,
                "password": password,
            })

        pass_entry.bind("<Return>", lambda _: submit("login"))

        ttk.Button(card, text="Войти в чат", style="Accent.TButton", command=lambda: submit("login")).pack(
            fill="x", pady=(0, 8)
        )
        ttk.Button(card, text="Создать аккаунт", style="Secondary.TButton", command=lambda: submit("register")).pack(
            fill="x"
        )

    def _prompt_edit_message(self, msg_id: int, old_text: str) -> None:
        from tkinter import simpledialog
        new_text = simpledialog.askstring("Редактировать сообщение", "Новый текст:", initialvalue=old_text, parent=self.root)
        if new_text and new_text.strip() and new_text.strip() != old_text:
            self._send_json({
                "action": "edit_message",
                "token": self.token,
                "msg_id": msg_id,
                "new_text": new_text.strip(),
            })

    def _build_chat_ui(self) -> None:
        self._clear_window()

        # 1. Верхняя панель
        top_bar = ttk.Frame(self.root, style="Panel.TFrame", padding=(16, 12))
        top_bar.pack(side="top", fill="x")

        ttk.Label(top_bar, text=f"●  {self.username}", style="Header.TLabel").pack(side="left")
        ttk.Button(top_bar, text="Выйти", style="Secondary.TButton", command=self._logout).pack(side="right")

        ttk.Button(top_bar, text="Профиль ⚙", style="Secondary.TButton", command=self._open_profile_settings).pack(
            side="right", padx=(0, 8)
        )

        self.reply_bar = ttk.Frame(self.root, style="Panel.TFrame", padding=(12, 4))
        self.reply_label = ttk.Label(self.reply_bar, text="", style="Reply.TLabel")
        self.reply_label.pack(side="left", fill="x", expand=True)
        ttk.Button(self.reply_bar, text="✕", style="Secondary.TButton", width=3, command=self._cancel_reply).pack(
            side="right", padx=(6, 0)
        )

        # 2. Нижняя панель ввода (упаковываем ДО центрального окна, чтобы она не выталкивалась!)
        bottom_bar = ttk.Frame(self.root, style="Panel.TFrame", padding=(12, 12))
        bottom_bar.pack(side="bottom", fill="x")

        ttk.Button(bottom_bar, text="📎", style="Secondary.TButton", width=3, command=self._pick_and_send_image).pack(
            side="left", padx=(0, 8)
        )

        self.msg_entry = ttk.Entry(bottom_bar, style="Dark.TEntry", font=("Segoe UI", 11))
        self.msg_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.msg_entry.bind("<Return>", lambda _: self._send_message())
        self.msg_entry.focus()

        ttk.Button(bottom_bar, text="Отправить", style="Accent.TButton", command=self._send_message).pack(side="right")

        # 3. Центральная область переписки (занимает всё оставшееся место посередине)
        chat_container = ttk.Frame(self.root, style="Main.TFrame", padding=(12, 10))
        chat_container.pack(fill="both", expand=True)

        self.chat_box = tk.Text(
            chat_container,
            state="disabled",
            wrap="word",
            bg=BG_CHAT,
            fg=TEXT_LIGHT,
            font=("Segoe UI", 11),
            relief="flat",
            padx=12,
            pady=12,
            spacing3=6,
            highlightthickness=1,
            highlightbackground=BORDER_COLOR,
            highlightcolor=BORDER_COLOR,
        )
        scrollbar = ttk.Scrollbar(
            chat_container,
            orient="vertical",
            command=self.chat_box.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.chat_box.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self.chat_box.pack(side="left", fill="both", expand=True)

        self.chat_box.tag_configure("time", foreground=TEXT_MUTED, font=("Consolas", 9))
        self.chat_box.tag_configure("author", foreground="#38d38c", font=("Segoe UI", 11, "bold"))
        self.chat_box.tag_configure("self_author", foreground="#7ce8b5", font=("Segoe UI", 11, "bold"))
        self.chat_box.tag_configure("body", foreground=TEXT_LIGHT, font=("Segoe UI", 11))

    def _open_profile_settings(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Настройки профиля")
        win.geometry("380x475")
        win.configure(bg=BG_PANEL)
        win.resizable(False, False)

        box = ttk.Frame(win, style="Panel.TFrame", padding=(24, 20))
        box.pack(fill="both", expand=True)

        ttk.Label(box, text="Смена пароля", style="Title.TLabel").pack(anchor="w", pady=(0, 12))

        ttk.Label(box, text="Текущий пароль", style="Field.TLabel").pack(anchor="w")
        old_entry = ttk.Entry(box, style="Dark.TEntry", show="•")
        old_entry.pack(fill="x", pady=(4, 10))

        ttk.Label(box, text="Новый пароль", style="Field.TLabel").pack(anchor="w")
        new_entry = ttk.Entry(box, style="Dark.TEntry", show="•")
        new_entry.pack(fill="x", pady=(4, 14))

        def do_change_pass() -> None:
            self._send_json({
                "action": "change_password",
                "token": self.token,
                "old_password": old_entry.get().strip(),
                "new_password": new_entry.get().strip(),
            })
            win.destroy()

        ttk.Button(box, text="Сохранить новый пароль", style="Accent.TButton", command=do_change_pass).pack(fill="x")

        ttk.Separator(box, orient="horizontal").pack(fill="x", pady=20)
        ttk.Label(box, text="Удаление профиля", style="Header.TLabel").pack(anchor="w", pady=(0, 6))
        ttk.Label(box, text="Введите пароль для подтверждения:", style="Field.TLabel").pack(anchor="w")

        del_entry = ttk.Entry(box, style="Dark.TEntry", show="•")
        del_entry.pack(fill="x", pady=(4, 12))

        def do_delete_account() -> None:
            if messagebox.askyesno("Подтверждение", "Точно удалить профиль без возможности восстановления?"):
                self._send_json({
                    "action": "delete_self",
                    "token": self.token,
                    "password": del_entry.get().strip(),
                })
                win.destroy()

        ttk.Button(box, text="Удалить мой аккаунт", style="Secondary.TButton", command=do_delete_account).pack(fill="x")


    def _send_message(self) -> None:
        text = self.msg_entry.get().strip()
        if not text:
            return
        self.msg_entry.delete(0, "end")
        self._send_json({
            "action": "send",
            "token": self.token,
            "text": text,
            "reply_to_id": self.reply_to_id,
        })
        self._cancel_reply()

    def _logout(self) -> None:
        self.username = None
        self.token = None
        self._save_token(None)
        self._build_auth_ui()


if __name__ == "__main__":
    root = tk.Tk()
    app = ChatClientApp(root)
    root.mainloop()