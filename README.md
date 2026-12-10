# ConsoleMessanger

Многопользовательский клиент-серверный мессенджер на Python с TCP-сокетами, кастомной мини-ORM на SQLite, ролевой системой модерации и графическим интерфейсом на `tkinter.ttk`.

## Архитектура проекта

* `manage.py` - единая CLI-точка управления проектом в стиле Django (`runserver`, `runclient`, `makemigrations`, `migrate`, `resetdb`, `createsuperuser`).
* `settings.py` - конфигурация путей, сетевых параметров (`HOST`, `PORT`) и переменных окружения для Docker.
* `server/`
  * `models.py` - декларативное описание таблиц (`User`, `Message`, `BannedIP`) и генератор SQL-миграций.
  * `login_and_register.py` - регистрация, аутентификация, SHA-256 хеширование паролей, управление токенами сессий и профилем.
  * `chat.py` - сохранение, редактирование и выборка последних 100 сообщений с поддержкой ответов (reply) и вложений.
  * `commands.py` - парсер слэш-команд на регулярных выражениях (`re`) с разграничением прав (`0` — пользователь, `1` — модератор, `2` — администратор).
  * `server_socket.py` - многопоточный TCP-сервер с протоколом NDJSON и рассылкой сообщений в реальном времени.
* `client/client_gui.py` - десктопный клиент на `tkinter.ttk` с поддержкой изображений (`Pillow`), ответов на сообщения, редактирования и окна активных блокировок.

## Быстрый старт

### 1. Запуск сервера в Docker (рекомендуется)
```bash
docker compose up --build -d
```

### 2. Локальный запуск без Docker
```bash
pip install -r requirements.txt
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### 3. Запуск клиента (или сборка `.exe`)
```bash
# Запуск из исходников
python manage.py runclient

# Сборка standalone .exe для Windows
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --paths . --name "ConsoleMessanger" client/client_gui.py
```

## Команды модерации в чате

* `/help` - список доступных команд для текущей роли.
* `/mute <username> <time> <cause>` - мут пользователя (`s`/`m`/`h`/`d`, например: `/mute Alex 10m спам`).
* `/unmute <username>` - снять мут.
* `/ban <username> <time> <cause>` - блокировка по IP-адресу.
* `/unban <username>` - снять бан по IP.
* `/list causes` - открыть окно со списком всех активных мутов и IP-банов.
* `/increase <username>` - повысить пользователя до модератора (только для администратора).
* `/delete <username>` - удалить аккаунт из базы данных (только для администратора).
