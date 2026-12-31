"""Backup and restore, as people do it in the app."""

import sqlite3
import subprocess
import sys

import pytest
from test_api import HEADERS, PASSWORD, account, anna, ben, client  # noqa: F401

from moneander import backup, db, security
from moneander.banking import service
from moneander.config import settings

SECRET = "ein langes Kennwort"


def make(c, password=SECRET):
    answer = c.post("/api/backup", json={"password": password})
    assert answer.status_code == 200, answer.text
    assert ".backup" in answer.headers["content-disposition"]
    return answer.content


def restore(c, data, password=SECRET):
    return c.post("/api/backup/restore", files={"file": ("x.backup", data)}, data={"password": password})


def move_house(tmp_path):
    """A new, empty server."""
    settings.data_dir, settings.config_dir = tmp_path / "data2", tmp_path / "config2"
    security._boxes.cache_clear()
    db.init()


def with_bookings(c, conn):
    giro = account(c)
    c.ok("POST", "/transactions", json={"account_id": giro, "date": "2026-12-01", "amount": -500, "payee": "Arzt"})
    conn.execute(
        "INSERT INTO connections (user_id, provider, name, secrets) VALUES (1, 'comdirect', 'c', ?)",
        (security.encrypt({"pin": "4711"}),),
    )


def rebuilt(data, change):
    """The same backup with a manipulated database."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        path, key = backup.unpack(data, SECRET, Path(folder))
        conn = sqlite3.connect(path, isolation_level=None)
        conn.executescript(change)
        conn.close()
        old = settings.data_dir, settings.config_dir
        settings.data_dir, settings.config_dir = Path(folder), Path(folder)
        security._boxes.cache_clear()
        (Path(folder) / "moneander.key").write_bytes(key)
        try:
            return backup.create(SECRET)
        finally:
            settings.data_dir, settings.config_dir = old
            security._boxes.cache_clear()


def test_to_a_new_server(anna, conn, tmp_path):  # noqa: F811
    with_bookings(anna, conn)
    data = make(anna)
    assert b"Arzt" not in data and b"4711" not in data and b"SQLite" not in data
    move_house(tmp_path)
    with client() as c:
        assert c.ok("GET", "/status")["ready"] is False
        assert "Passwort" in restore(c, data, "falsches Kennwort").json()["detail"]
        assert c.ok("GET", "/status")["ready"] is False
        assert restore(c, data).status_code == 200
        c.fails("GET", "/me", 401)  # nobody is logged in through a backup
        c.ok("POST", "/login", json={"username": "Anna", "password": PASSWORD})
        assert [t["payee"] for t in c.ok("GET", "/transactions")["items"]] == ["Arzt"]
        # The key came along, so the bank logins still work.
        with db.connect() as new:
            assert security.decrypt(new.execute("SELECT secrets FROM connections").fetchone()[0]) == {"pin": "4711"}
            assert new.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        # The next start finds everything in order.
        db.init()
        c.ok("GET", "/transactions")


def test_back_to_an_earlier_day(anna, conn):  # noqa: F811
    with_bookings(anna, conn)
    data = make(anna)
    tx = anna.ok("GET", "/transactions")["items"][0]["id"]
    anna.ok("PATCH", f"/transactions/{tx}", json={"notes": "danach"})
    with client() as other:
        other.ok("POST", "/login", json={"username": "Anna", "password": PASSWORD})
        assert restore(anna, data).status_code == 200
        other.fails("GET", "/me", 401)
    anna.ok("POST", "/login", json={"username": "Anna", "password": PASSWORD})
    assert anna.ok("GET", f"/transactions/{tx}")["notes"] == ""
    # What was there before is still there, for the case that it was the wrong file.
    before = sqlite3.connect(settings.data_dir / "before-restore.sqlite")
    assert before.execute("SELECT notes FROM transactions").fetchone()[0] == "danach"
    assert (settings.data_dir / "before-restore.sqlite").stat().st_mode & 0o077 == 0
    assert (settings.config_dir / "before-restore.key").exists()
    assert not list(settings.upload_dir.iterdir())


def test_only_for_the_admin(anna, ben):  # noqa: F811
    data = make(anna)
    ben.fails("POST", "/backup", 403, json={"password": SECRET})
    assert restore(ben, data).status_code == 403
    with client() as stranger:
        assert restore(stranger, data).status_code == 401
        stranger.fails("POST", "/backup", 401, json={"password": SECRET})
    anna.fails("POST", "/backup", 422, json={"password": "kurz"})
    ben.ok("GET", "/me")


@pytest.mark.parametrize(
    "change, answer",
    [
        ("PRAGMA user_version = 99", "neueren Version"),
        ("PRAGMA user_version = 0", "beschädigt"),
        ("CREATE TRIGGER t AFTER INSERT ON users BEGIN UPDATE users SET is_admin = 1; END", "beschädigt"),
        ("CREATE VIEW v AS SELECT * FROM users", "beschädigt"),
        ("DROP TABLE tagged", "beschädigt"),
        ("UPDATE users SET is_admin = 0", "verwaltet"),
    ],
)
def test_refuses_what_does_not_fit(anna, conn, change, answer):  # noqa: F811
    data = rebuilt(make(anna), change)
    before = list(conn.iterdump())
    result = restore(anna, data)
    assert result.status_code == 400 and answer in result.json()["detail"]
    assert list(conn.iterdump()) == before


def test_refuses_damaged_files(anna, conn):  # noqa: F811
    data = make(anna)
    before = list(conn.iterdump())
    for broken in (b"", b"hallo", data[:-1], data[:60], data[:100] + b"x" + data[101:], b"X" + data[1:]):
        assert restore(anna, broken).status_code == 400
    assert list(conn.iterdump()) == before


def test_from_an_older_version(anna, tmp_path):  # noqa: F811
    """Backups are kept for years: from every version so far."""
    import io
    import os
    import zipfile

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    for version in range(1, len(db.MIGRATIONS) + 1):
        old = tmp_path / f"old{version}.sqlite"
        conn = sqlite3.connect(old, isolation_level=None)
        db.migrate(conn, version)
        conn.execute("INSERT INTO users (username, display_name, pw_hash, is_admin) VALUES ('Alt', 'Alt', 'x', 1)")
        conn.close()
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.write(old, "moneander.sqlite")
            z.writestr("moneander.key", security.read_key())
        salt, nonce = os.urandom(16), os.urandom(12)
        box = AESGCM(security.file_key(SECRET, salt)).encrypt(nonce, packed.getvalue(), backup.MAGIC)
        backup.restore(backup.MAGIC + salt + nonce + box, SECRET)
        with db.connect() as live:
            assert live.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
            assert live.execute("SELECT username FROM users").fetchone()[0] == "Alt"


def test_not_while_a_bank_is_fetched(anna):  # noqa: F811
    data = make(anna)
    job = service.Job(1, 1, True)
    service._jobs[job.id] = job
    try:
        assert "Bankabruf" in restore(anna, data).json()["detail"]
    finally:
        del service._jobs[job.id]
    assert restore(anna, data).status_code == 200


def test_large_file_on_an_empty_server(tmp_path):
    with client() as c:
        # More than other requests may hold, but it is read and refused for its content.
        assert "keine Sicherung" in restore(c, b"x" * 3_000_000).json()["detail"]
        c.ok("POST", "/setup", json={"username": "Anna", "password": PASSWORD})
        c.cookies.clear()
        assert restore(c, b"x" * 3_000_000).status_code == 413


def test_command_line(anna, tmp_path):  # noqa: F811
    env = {
        "MONEANDER_DATA_DIR": str(settings.data_dir), "MONEANDER_CONFIG_DIR": str(settings.config_dir),
        "MONEANDER_BACKUP_PASSWORD": SECRET,
    }  # fmt: skip

    def run(*args):
        return subprocess.run([sys.executable, "-m", "moneander.backup", *args], check=False, env=env, capture_output=True)

    made = run("create", "-")
    assert made.returncode == 0, made.stderr
    (tmp_path / "x.backup").write_bytes(made.stdout)
    assert run("create", str(tmp_path / "y.backup")).returncode == 0
    assert run("unpack", str(tmp_path / "x.backup"), str(tmp_path / "out")).returncode == 0
    assert sqlite3.connect(tmp_path / "out/moneander.sqlite").execute("SELECT username FROM users").fetchone() == ("Anna",)
    assert (tmp_path / "out/moneander.key").read_bytes() == security.read_key()
    assert {f.stat().st_mode & 0o777 for f in [tmp_path / "y.backup", *(tmp_path / "out").iterdir()]} == {0o600}
    assert restore(anna, made.stdout).status_code == 200

    env["MONEANDER_DATA_DIR"] = str(tmp_path / "nothing")
    empty = run("create", "-")
    assert (empty.returncode, empty.stdout) == (1, b"")
    assert b"no Moneander database" in empty.stderr
