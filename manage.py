"""Narzędzia administracyjne.

    python manage.py init                 # utwórz bazę i domyślne kategorie
    python manage.py create-user ola      # utwórz użytkownika / zmień hasło (pyta o hasło)
    python manage.py backup [folder]      # kopia bazy z rotacją (domyślnie data/backups, 30 kopii)
"""
import getpass
import sys
from pathlib import Path

from app.auth import create_user
from app.backup import rotate_backup
from app.db import connect, db_path, init_db
from app.seed import apply_local_rules, ensure_defaults, seed_categories


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd = argv[0]
    conn = connect()
    init_db(conn)
    if cmd == "init":
        n = seed_categories(conn)
        ensure_defaults(conn)
        apply_local_rules(conn)
        print(f"Baza: {db_path()} (dodano kategorii: {n})")
    elif cmd == "create-user":
        if len(argv) < 2:
            print("Podaj nazwę użytkownika.")
            return 1
        pw = getpass.getpass("Hasło (min. 10 znaków): ")
        if pw != getpass.getpass("Powtórz hasło: "):
            print("Hasła się różnią.")
            return 1
        create_user(conn, argv[1], pw)
        print(f"Użytkownik {argv[1].lower()} gotowy.")
    elif cmd == "backup":
        folder = Path(argv[1]).expanduser() if len(argv) > 1 else db_path().parent / "backups"
        print(rotate_backup(folder))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
