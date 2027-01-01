import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .categorize.defaults import shown_name
from .config import settings

# Accounts for daily use, and those where money is put aside
SPENDING_KINDS = ("giro", "card", "cash")
SAVING_KINDS = ("savings", "depot")

# Later schema changes are appended here; the position is stored in PRAGMA user_version.
MIGRATIONS = [
    (Path(__file__).parent / name).read_text()
    for name in (
        "schema.sql",
        "schema2.sql",
        "schema3.sql",
        "schema4.sql",
        "schema5.sql",
        "schema6.sql",
        "schema7.sql",
        "schema8.sql",
    )
]


def connect() -> sqlite3.Connection:
    # Autocommit mode: transactions are opened explicitly with tx().
    conn = sqlite3.connect(settings.db_path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("shown_name", 2, shown_name)
    return conn


@contextmanager
def tx(conn: sqlite3.Connection):
    """All or nothing. Nested use joins the outer transaction."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def init() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.chmod(0o700)
    settings.upload_dir.mkdir(exist_ok=True)
    for leftover in settings.upload_dir.iterdir():
        shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()
    # Statements on their way in stay with the other data; the rest of the container is read-only.
    tempfile.tempdir = str(settings.upload_dir)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        migrate(conn)
    finally:
        conn.close()


def migrate(conn: sqlite3.Connection, target: int = len(MIGRATIONS)) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise RuntimeError("The database comes from a newer version of Moneander.")
    # Off as SQLite wants it for replacing a table; has no effect inside a transaction.
    conn.execute("PRAGMA foreign_keys = OFF")
    for number, script in enumerate(MIGRATIONS[version:target], version + 1):
        conn.executescript(f"BEGIN; {script}; PRAGMA user_version = {number}; COMMIT;")


def placeholders(items) -> str:
    return ",".join("?" * len(items))
