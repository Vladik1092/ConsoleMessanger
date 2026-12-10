from contextlib import closing
import sqlite3
import sys

from server.login_and_register import AuthManager
from server.models import MigrationManager, User
from server.server_socket import run_server

def createsuperuser(auth: AuthManager) -> None:
    username = input("Username: ").strip()
    password = input("Password: ").strip()

    if not username or not password:
        print("Error: Username and password cannot be empty.")
        return

    try:
        with closing(sqlite3.connect(auth.db_path)) as conn:
            with conn:
                conn.execute(
                    f"INSERT INTO {User.table_name} (username, password, role) VALUES (?, ?, ?)",
                    (username, auth._hash_password(password), 2),
                )
        print("Successfully created superuser.")
    except sqlite3.IntegrityError:
        print("Error: Username already exists.")
    except sqlite3.OperationalError:
        print("Error: Tables not found. Run 'python manage.py migrate' first.")

def resetdb(migrator: MigrationManager) -> None:
    confirm = input("Are you sure you want to wipe the database? [y/N]: ").strip().lower()
    if confirm == "y":
        migrator.reset_db()
        print("Database has been wiped and re-initialized.")
    else:
        print("Operation cancelled.")

def print_help() -> None:
    print(
        "Commands for manage.py:\n"
        "  python manage.py runserver        — Start TCP socket server\n"
        "  python manage.py runclient        — Launch Tkinter GUI client\n"
        "  python manage.py createsuperuser  — Create admin (role=2)\n"
        "  python manage.py makemigrations   — Generate SQL migration from models.py\n"
        "  python manage.py migrate          — Apply migrations to DB\n"
        "  python manage.py resetdb          — Wipe all data and recreate tables\n"
        "  python manage.py help             — Show this help message"
    )

def main() -> None:
    auth = AuthManager()
    migrator = MigrationManager()

    if len(sys.argv) < 2:
        print_help()
        return

    command = sys.argv[1]

    match command:
        case "runserver":
            run_server()
        case "runclient":
            import tkinter as tk
            from client.client_gui import ChatClientApp  # проверьте ваш путь к client_gui

            root = tk.Tk()
            ChatClientApp(root)
            root.mainloop()
        case "createsuperuser":
            createsuperuser(auth)
        case "makemigrations":
            file_path = migrator.makemigrations()
            print(f"Migrations for models created: {file_path.name}")
        case "migrate":
            migrator.migrate()
            print("Operations to perform: Apply all migrations... OK")
        case "resetdb":
            resetdb(migrator)
        case "help" | "print_help" | "--help" | "-h":
            print_help()
        case _:
            print(f"Unknown command: '{command}'\n")
            print_help()

if __name__ == "__main__":
    main()
