"""Up to version 0.4 the app was called BankGuru. Whoever started with it must not notice the new name."""

from contextlib import closing

import pytest
from cryptography.fernet import Fernet
from test_api import PASSWORD, Client, anna  # noqa: F401
from test_backup import SECRET, restore

from moneander import autobackup, backup, db, security
from moneander.app import app
from moneander.config import Settings, env, settings


def test_old_variables(monkeypatch):
    monkeypatch.setenv("BANKGURU_PUBLIC_URL", "https://alt.example.com/")
    monkeypatch.setenv("BANKGURU_PASSWORD_LOGIN", "0")
    monkeypatch.setenv("MONEANDER_PASSWORD_LOGIN", "")  # what a compose file makes of a variable that is not set
    assert Settings().public_url == "https://alt.example.com" and not Settings().password_login
    monkeypatch.setenv("MONEANDER_PUBLIC_URL", "https://neu.example.com")
    assert Settings().public_url == "https://neu.example.com"
    assert env("SOMETHING_ELSE", "standard") == "standard"


def test_old_files_stay(tmp_path):
    settings.data_dir, settings.config_dir = tmp_path / "d", tmp_path / "c"
    settings.data_dir.mkdir()
    settings.config_dir.mkdir()
    key = Fernet.generate_key()
    (settings.config_dir / "bankguru.key").write_bytes(key)
    (settings.data_dir / "bankguru.sqlite").touch()
    db.init()
    assert settings.db_path.name == "bankguru.sqlite" and not (settings.data_dir / "moneander.sqlite").exists()
    assert security.read_key() == key and not (settings.config_dir / "moneander.key").exists()
    security.replace_key(other := Fernet.generate_key())
    assert (settings.config_dir / "bankguru.key").read_bytes() == other
    with pytest.raises(ValueError, match=r"config/bankguru\.key"):
        security.decrypt("2:AAAA")


def test_new_files_have_the_new_name():
    assert settings.db_path.name == "moneander.sqlite" and settings.key_path.name == "moneander.key"


def test_login_saved_by_0_4():
    """Made with version 0.4.0. If this fails, everybody loses the saved bank logins."""
    security.replace_key(b"Ssr6BT_c_hS9IqmzKQYiDrchRKcRfmxeLiPCZSdk-SU=")
    assert security.decrypt("2:QmcBHyNRZ7dWNzADWSHKsbDjRxVEG6DVRqtyWPuMHxeUBsrXgEoJVrLPew==") == {"pin": "4711"}


def test_backup_made_by_0_4(anna, monkeypatch):  # noqa: F811
    with monkeypatch.context() as earlier:
        for name, old in zip(("MAGIC", "DATABASE", "KEY"), backup.OLD, strict=True):
            earlier.setattr(backup, name, old)
        data = backup.create(SECRET)
    assert data.startswith(b"BANKGURU BACKUP 1\n")
    assert restore(anna, data).status_code == 200
    with closing(db.connect()) as conn:
        assert conn.execute("SELECT username FROM users").fetchone()[0] == "Anna"


def test_automatic_backups_from_before_count_too():
    settings.backup_dir.mkdir()
    for name in ("bankguru-2026-12-30-030000", "moneander-2026-12-31-030000", "other-2026-12-31-030000"):
        (settings.backup_dir / f"{name}.backup").touch()
    assert [path.name[:9] for _, path, _ in autobackup.files()] == ["moneander", "bankguru-"]


def test_page_that_was_open_during_the_update(anna):  # noqa: F811
    login = {"username": "anna", "password": PASSWORD}
    with Client(app) as c:
        assert c.post("/api/login", json=login, headers={"X-Requested-With": "bankguru"}).status_code == 200
        assert c.post("/api/login", json=login, headers={"X-Requested-With": "other"}).status_code == 403
