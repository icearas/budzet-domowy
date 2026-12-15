"""Kopie zapasowe bazy SQLite (bezpieczne przy działającej aplikacji)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app.db import connect, db_path

TABLES = ("categories", "plans", "transactions", "rules", "settings")


def backup_to(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = connect()
    try:
        out = sqlite3.connect(dest)
        with out:
            src.backup(out)
        out.close()
    finally:
        src.close()
    return dest


def rotate_backup(folder: Path, keep: int = 30) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = backup_to(folder / f"budzet-{stamp}.db")
    files = sorted(folder.glob("budzet-*.db"))
    for old in files[:-keep]:
        old.unlink()
    return path


def export_json(conn: sqlite3.Connection) -> dict:
    return {
        "app": "budzet",
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        **{t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in TABLES},
    }


def restore_json(conn: sqlite3.Connection, data: dict) -> dict:
    if data.get("app") != "budzet":
        raise ValueError("To nie jest plik eksportu tej aplikacji.")
    # kopia bezpieczeństwa przed nadpisaniem
    rotate_backup(db_path().parent / "backups", keep=60)
    counts = {}
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for t in reversed(TABLES):
            conn.execute(f"DELETE FROM {t}")
        for t in TABLES:
            rows = data.get(t, [])
            allowed = {c[1] for c in conn.execute(f"PRAGMA table_info({t})")}
            for r in rows:
                if not set(r) <= allowed:
                    raise ValueError(f"Nieznane kolumny w tabeli {t}.")
                cols = ", ".join(r.keys())
                marks = ", ".join("?" for _ in r)
                conn.execute(f"INSERT INTO {t} ({cols}) VALUES ({marks})", tuple(r.values()))
            counts[t] = len(rows)
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return counts
