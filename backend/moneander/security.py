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

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import settings

SESSION_SECONDS = 30 * 24 * 3600
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
# Each one takes 32 MB, and nobody has to be logged in to cause it.
_few_at_once = threading.BoundedSemaphore(2)


def _scrypt(password: str, salt: bytes) -> bytes:
    with _few_at_once:
        return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)


def file_key(password: str, salt: bytes) -> bytes:
    """Four times the work of a login, because a copied file can be attacked without any limit."""
    with _few_at_once:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024 * 1024, dklen=32)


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


AES256 = "2:"  # how it starts; anything else is Fernet (AES-128) from earlier versions


@cache
def _boxes() -> tuple[AESGCM, Fernet]:
    """Both from the 32 random bytes in the key file, so that it stays valid."""
    path = settings.key_path
    if not path.exists():
        settings.config_dir.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(Fernet.generate_key())
    stored = path.read_bytes().strip()
    earlier = Fernet(stored)  # checks the length, too
    # The old name of the app has to stay in here: with another one no saved login could be read.
    key = HKDF(SHA256(), 32, salt=None, info=b"bankguru secrets").derive(base64.urlsafe_b64decode(stored))
    return AESGCM(key), earlier


def read_key() -> bytes:
    _boxes()  # creates it, if nothing was encrypted yet
    return settings.key_path.read_bytes().strip()


def replace_key(key: bytes) -> None:
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    new = settings.key_path.with_suffix(".new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(key)
    new.replace(settings.key_path)
    _boxes.cache_clear()


def encrypt(value) -> str:
    nonce = os.urandom(12)
    return AES256 + base64.b64encode(nonce + _boxes()[0].encrypt(nonce, json.dumps(value).encode(), None)).decode()


def decrypt(blob: str | None):
    if not blob:
        return None
    try:
        box, earlier = _boxes()
        if not blob.startswith(AES256):
            return json.loads(earlier.decrypt(blob.encode()))
        raw = base64.b64decode(blob.removeprefix(AES256))
        return json.loads(box.decrypt(raw[:12], raw[12:], None))
    except (InvalidToken, InvalidTag, ValueError):
        raise ValueError(
            f"Die gespeicherten Zugangsdaten passen nicht zum Schlüssel in config/{settings.key_path.name}. "
            "Stelle den alten Schlüssel wieder her oder gib die Zugangsdaten neu ein."
        ) from None


def _renewed(blob: str | None) -> str | None:
    if not blob or blob.startswith(AES256):
        return blob
    try:
        return encrypt(decrypt(blob))
    except ValueError:  # the key is lost; whoever uses the login is told
        return blob


def renew(conn) -> None:
    """Encrypts again what comes from an earlier version."""
    conn.create_function("renewed", 1, _renewed)
    conn.execute("UPDATE connections SET secrets = renewed(secrets), state = renewed(state)")
    conn.execute("UPDATE user_secrets SET value = renewed(value)")
    conn.execute(
        """UPDATE settings SET value = json_set(value, '$.secret', renewed(json_extract(value, '$.secret')))
           WHERE key = 'auto_backup'"""
    )
