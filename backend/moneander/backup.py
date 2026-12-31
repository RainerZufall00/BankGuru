"""A backup is one encrypted file with everything: the database and the key for the bank logins.

    python -m moneander.backup create FILE     (- = standard output)
    python -m moneander.backup unpack FILE DIR (gives a plain SQLite database and the key)

The password comes from MONEANDER_BACKUP_PASSWORD or is asked for.

Layout: MAGIC, 16 bytes salt, 12 bytes nonce, then a zip archive encrypted with AES-256-GCM.
The key is scrypt(password, salt, n=2^17, r=8, p=1); MAGIC is authenticated, too.
"""

import argparse
import getpass
import io
import os
import re
import sqlite3
import sys
import tempfile
import threading
import zipfile
from contextlib import closing
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import db, security, texts
from .config import env, settings

MAGIC = b"MONEANDER BACKUP 1\n"
DATABASE, KEY = "moneander.sqlite", "moneander.key"
OLD = b"BANKGURU BACKUP 1\n", "bankguru.sqlite", "bankguru.key"  # the same up to version 0.4
MAX_DATABASE = 2 * 1024**3
MIN_PASSWORD = 10
_one_at_a_time = threading.Lock()  # database and key belong together


class BackupError(ValueError):
    pass


def create(password: str) -> bytes:
    if len(password) < MIN_PASSWORD:
        raise BackupError("Das Passwort braucht mindestens 10 Zeichen.")
    salt = os.urandom(16)
    return create_with(salt, security.file_key(password, salt))


def create_with(salt: bytes, key: bytes) -> bytes:
    """With the key that file_key() has made from a password and this salt."""
    with tempfile.TemporaryDirectory() as folder, _one_at_a_time:
        copy = Path(folder) / DATABASE
        _copy_database(copy)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, DATABASE)
            z.writestr(KEY, security.read_key())
    nonce = os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, packed.getvalue(), MAGIC)


def _copy_database(target: Path) -> None:
    """A consistent copy, even while somebody is writing. Nobody stays logged in with it."""
    with closing(db.connect()) as live, closing(sqlite3.connect(target, isolation_level=None)) as copy:
        try:
            live.backup(copy)
            sound = copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        except sqlite3.DatabaseError as e:
            if getattr(e, "sqlite_errorcode", 0) & 0xFF not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            sound = False
        if not sound:  # must not take the place of an earlier, sound backup
            raise BackupError(
                "Die Datenbank auf dem Server ist beschädigt. Stelle eine frühere Sicherung wieder her."
            )
        copy.execute("PRAGMA journal_mode = DELETE")
        copy.execute("DELETE FROM sessions")
        copy.execute("VACUUM")
    target.chmod(0o600)


def unpack(data: bytes, password: str, folder: Path) -> tuple[Path, bytes]:
    magic, database, key_name = OLD if data.startswith(OLD[0]) else (MAGIC, DATABASE, KEY)
    start = len(magic)
    if not data.startswith(magic) or len(data) < start + 28:
        raise BackupError("Das ist keine Sicherung von Moneander.")
    salt, nonce = data[start : start + 16], data[start + 16 : start + 28]
    try:
        packed = AESGCM(security.file_key(password, salt)).decrypt(nonce, data[start + 28 :], magic)
    except InvalidTag:
        raise BackupError("Das Passwort stimmt nicht, oder die Datei ist beschädigt.") from None
    path = folder / DATABASE
    try:
        with zipfile.ZipFile(io.BytesIO(packed)) as z:
            if z.getinfo(database).file_size > MAX_DATABASE:
                raise BackupError("Die Datenbank in der Sicherung ist zu groß.")
            key = z.read(key_name)
            with (
                z.open(database) as packed_db,
                os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as f,
            ):
                while block := packed_db.read(1024 * 1024):
                    f.write(block)
        Fernet(key)
    except (KeyError, zipfile.BadZipFile, ValueError) as e:
        if isinstance(e, BackupError):
            raise
        raise BackupError("Die Sicherung ist unvollständig.") from None
    return path, key


def _schema(conn) -> set[tuple]:
    def plain(sql):
        return re.sub(r"\s+", " ", re.sub(r"--[^\n]*", "", sql or "")).strip()

    return {(r[0], r[1], plain(r[2])) for r in conn.execute("SELECT type, name, sql FROM sqlite_master")}


def _check(path: Path) -> None:
    """Only a sound database that Moneander itself has made, brought up to date."""
    with closing(sqlite3.connect(path, isolation_level=None)) as conn, closing(sqlite3.connect(":memory:")) as own:
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > len(db.MIGRATIONS):
                raise BackupError("Die Sicherung stammt von einer neueren Version. Aktualisiere zuerst Moneander.")
            own.isolation_level = None
            db.migrate(own, version)
            sound = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            if not version or not sound or _schema(conn) != _schema(own):
                raise BackupError("Die Datenbank in der Sicherung ist beschädigt.")
            db.migrate(conn)
            if not conn.execute("SELECT 1 FROM users WHERE is_admin").fetchone():
                raise BackupError("In der Sicherung ist niemand, der Moneander verwaltet.")
            conn.execute("DELETE FROM sessions")
        except sqlite3.DatabaseError:
            raise BackupError("Die Datenbank in der Sicherung ist beschädigt.") from None


def restore(data: bytes, password: str) -> None:
    """Replaces everything. What was there before stays next to it as before-restore.*

    The caller makes sure that no fetch runs and forgets what is kept in memory.
    """
    with tempfile.TemporaryDirectory() as folder:
        path, key = unpack(data, password, Path(folder))
        _check(path)
        with _one_at_a_time:
            with closing(db.connect()) as live:
                if live.execute("SELECT 1 FROM users").fetchone():
                    _keep_old(live)
                with closing(sqlite3.connect(path)) as new:
                    new.backup(live)  # one transaction: others see either the old or the new state
            security.replace_key(key)
            with closing(db.connect()) as live:
                security.renew(live)


def _keep_old(live) -> None:
    old = settings.data_dir / "before-restore.sqlite"
    old.unlink(missing_ok=True)
    with closing(sqlite3.connect(old)) as copy:
        live.backup(copy)
    old.chmod(0o600)
    key = settings.config_dir / "before-restore.key"
    key.unlink(missing_ok=True)
    with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(security.read_key())


def write(path: Path, data: bytes) -> None:
    """Only the owner may read it."""
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def main() -> None:
    texts.speak("en")  # like everything on the command line
    parser = argparse.ArgumentParser(prog="python -m moneander.backup")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create").add_argument("file")
    out = commands.add_parser("unpack")
    out.add_argument("file")
    out.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "create":
        if not settings.db_path.exists():
            sys.exit(f"There is no Moneander database in {settings.data_dir}")
        settings.upload_dir.mkdir(exist_ok=True)
        tempfile.tempdir = str(settings.upload_dir)  # the container can write nowhere else
    password = env("BACKUP_PASSWORD") or getpass.getpass("Password: ")
    try:
        if args.command == "create":
            data = create(password)
            if args.file == "-":
                sys.stdout.buffer.write(data)
            else:
                write(Path(args.file), data)
        else:
            args.folder.mkdir(parents=True, exist_ok=True)
            _, key = unpack(Path(args.file).read_bytes(), password, args.folder)
            write(args.folder / KEY, key)
    except (BackupError, OSError) as e:
        sys.exit(texts.tr(str(e)))


if __name__ == "__main__":
    main()
