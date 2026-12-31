"""Backups by themselves: every day or every week a file in settings.backup_dir, and the oldest ones go.

The password is not kept, only the key made from it, encrypted like the bank logins.
"""

import json
import logging
import re
import sqlite3
import threading
from base64 import b64decode, b64encode
from contextlib import closing, contextmanager, suppress
from datetime import datetime, time, timedelta
from os import urandom
from pathlib import Path

from . import backup, security
from .backup import BackupError
from .config import settings
from .db import connect, tx

log = logging.getLogger("moneander")
NIGHT = time(3)
RETRY = timedelta(hours=1)
# Only files with such a name are ever deleted. Local time, like the clock of the server.
NAME, FORMAT = re.compile(r"(?:moneander|bankguru)-(\d{4}-\d\d-\d\d-\d{6})\.backup"), "%Y-%m-%d-%H%M%S"
_one_at_a_time = threading.Lock()


def load(conn) -> dict | None:
    """every (days), keep (files), secret, failed ({at, text} of the last try, else None); None = off"""
    row = conn.execute("SELECT value FROM settings WHERE key = 'auto_backup'").fetchone()
    return json.loads(row["value"]) if row else None


def _save(conn, config: dict | None) -> None:
    if config is None:
        conn.execute("DELETE FROM settings WHERE key = 'auto_backup'")
    else:
        conn.execute("INSERT OR REPLACE INTO settings VALUES ('auto_backup', ?)", (json.dumps(config),))


def files() -> list[tuple[datetime, Path, int]]:
    """When, which file, how large; newest first."""
    try:
        names = [
            (match[1], path) for path in settings.backup_dir.iterdir() if (match := NAME.fullmatch(path.name))
        ]
    except OSError:  # not there before the first backup
        return []
    found = []
    for name, path in names:
        with suppress(ValueError, OSError):  # no such day, or gone in the meantime
            found.append((datetime.strptime(name, FORMAT), path, path.stat().st_size))
    return sorted(found, reverse=True)


def next_run(config: dict, now: datetime) -> datetime:
    """The night after the last one; now, if a server that was off has missed it."""
    done = [at for at, *_ in files() if at <= now]
    return max(now, datetime.combine(done[0] + timedelta(days=config["every"]), NIGHT)) if done else now


@contextmanager
def _folder():
    folder = settings.backup_dir
    try:
        yield folder
    except (OSError, sqlite3.Error) as e:
        log.error("backup: %s", type(e).__name__)
        raise BackupError(
            f"Die Sicherung ließ sich nicht schreiben. Ist genug Platz frei, und darf Moneander in den Ordner {folder} schreiben?"
        ) from None


def _make(config: dict) -> None:
    try:
        salt, key = map(b64decode, security.decrypt(config["secret"]))
    except ValueError:
        raise BackupError("Bitte leg das Passwort für die automatische Sicherung neu fest.") from None
    with _folder() as folder:
        data = backup.create_with(salt, key)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = folder / f"moneander-{datetime.now().strftime(FORMAT)}.backup"
        part = folder / "moneander.part"  # never half a file under the right name
        try:
            backup.write(part, data)
            part.replace(new)
        finally:
            part.unlink(missing_ok=True)
    _tidy(config, new)


def _tidy(config: dict, new: Path | None = None) -> None:
    others = [path for _, path, _ in files() if path != new]  # new stays, even if the clock is wrong
    with _folder():
        for path in others[config["keep"] - bool(new) :]:
            path.unlink(missing_ok=True)


def _run(conn, config: dict) -> None:
    """What went wrong is kept for the people who manage Moneander."""
    _note(conn, None)  # first, so that it is not in the backup
    try:
        _make(config)
    except BackupError as e:
        _note(conn, {"at": datetime.now().isoformat(timespec="seconds"), "text": str(e)})


def _note(conn, failed: dict | None) -> None:
    with tx(conn):
        if config := load(conn):  # may have been switched off in the meantime
            _save(conn, config | {"failed": failed})


def run_due() -> None:
    with closing(connect()) as conn, _one_at_a_time:
        config, now = load(conn), datetime.now()
        if not config or next_run(config, now) > now:
            return
        if config["failed"] and abs(now - datetime.fromisoformat(config["failed"]["at"])) < RETRY:
            return
        _run(conn, config)


def switch_on(conn, every: int, keep: int, password: str | None) -> None:
    """Makes the first backup at once, so that a folder that cannot be used shows right away."""
    with _one_at_a_time:
        old = load(conn)
        if password:
            salt = urandom(16)
            secret = security.encrypt([b64encode(x).decode() for x in (salt, security.file_key(password, salt))])
            config = {"every": every, "keep": keep, "secret": secret, "failed": None}
            _save(conn, config)
            try:
                _make(config)
            except BackupError:
                _save(conn, old)
                raise
        elif not old:
            raise BackupError("Das Passwort braucht mindestens 10 Zeichen.")
        else:
            config = old | {"every": every, "keep": keep}
            _save(conn, config)
            if config["failed"]:
                _run(conn, config)
            else:
                _tidy(config)


def switch_off(conn) -> None:
    """The files stay."""
    with _one_at_a_time:
        _save(conn, None)
