"""Logowanie: hasła hashowane scryptem (biblioteka standardowa), sesja w podpisanym ciasteczku."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import sqlite3
import time

from fastapi import HTTPException, Request

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=len(expected))
    return hmac.compare_digest(digest, expected)


def create_user(conn: sqlite3.Connection, username: str, password: str) -> None:
    if len(password) < 10:
        raise ValueError("Hasło musi mieć co najmniej 10 znaków.")
    conn.execute(
        "INSERT INTO users(username, pw_hash) VALUES (?, ?) "
        "ON CONFLICT(username) DO UPDATE SET pw_hash = excluded.pw_hash",
        (username.strip().lower(), hash_password(password)),
    )
    conn.commit()


# Prosty limit prób logowania (w pamięci procesu).
_FAILED: dict[str, list[float]] = {}
_WINDOW = 15 * 60
_MAX_FAILS = 8


def check_rate_limit(key: str) -> None:
    now = time.time()
    attempts = [t for t in _FAILED.get(key, []) if now - t < _WINDOW]
    _FAILED[key] = attempts
    if len(attempts) >= _MAX_FAILS:
        raise HTTPException(429, "Zbyt wiele nieudanych prób. Spróbuj za kilkanaście minut.")


def register_failure(key: str) -> None:
    _FAILED.setdefault(key, []).append(time.time())


def require_user(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise HTTPException(401, "Zaloguj się.")
    return user
