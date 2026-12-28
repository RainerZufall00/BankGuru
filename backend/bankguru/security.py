"""Passwords, sessions and encryption of bank logins."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from functools import cache

from cryptography.fernet import Fernet, InvalidToken

from .config import settings

SESSION_SECONDS = 30 * 24 * 3600
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
# Each one takes 32 MB, and nobody has to be logged in to cause it.
_few_at_once = threading.BoundedSemaphore(2)


def _scrypt(password: str, salt: bytes) -> bytes:
    with _few_at_once:
        return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return base64.b64encode(salt + _scrypt(password, salt)).decode()


def check_password(password: str, stored: str) -> bool:
    raw = base64.b64decode(stored)
    return hmac.compare_digest(_scrypt(password, raw[:16]), raw[16:])


@cache
def dummy_hash() -> str:
    """Compared against for unknown names, so that a login takes equally long either way."""
    return hash_password(secrets.token_hex(8))


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    conn.execute(
        "INSERT INTO sessions VALUES (?, ?, ?)", (_digest(token), user_id, int(time.time()) + SESSION_SECONDS)
    )
    return token


def session_user(conn, token: str | None):
    if not token:
        return None
    return conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?",
        (_digest(token), int(time.time())),
    ).fetchone()


def end_session(conn, token: str | None) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token or ""),))


@cache
def _fernet() -> Fernet:
    path = settings.config_dir / "bankguru.key"
    if not path.exists():
        settings.config_dir.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(path.read_bytes().strip())


def encrypt(value) -> str:
    return _fernet().encrypt(json.dumps(value).encode()).decode()


def decrypt(blob: str | None):
    if not blob:
        return None
    try:
        return json.loads(_fernet().decrypt(blob.encode()))
    except InvalidToken:
        raise ValueError(
            "Die gespeicherten Zugangsdaten passen nicht zum Schlüssel in config/bankguru.key. "
            "Stelle den alten Schlüssel wieder her oder gib die Zugangsdaten neu ein."
        ) from None
