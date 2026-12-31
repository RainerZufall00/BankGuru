"""Backups that Moneander makes by itself."""

import json
import os
from datetime import datetime, timedelta

import pytest
from test_api import PASSWORD, anna, ben, client  # noqa: F401
from test_backup import SECRET, move_house, restore, with_bookings

from moneander import autobackup, security
from moneander.config import settings

ON = {"every": 1, "keep": 3, "password": SECRET}


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        moment = datetime(2026, 12, 30, 15, 0)

        @classmethod
        def now(cls, tz=None):
            return cls.moment.astimezone(tz) if tz else cls.moment

    monkeypatch.setattr(autobackup, "datetime", Clock)
    monkeypatch.setattr("moneander.routes.data.datetime", Clock)

    def at(text):
        Clock.moment = datetime.fromisoformat(text)
        autobackup.run_due()
        return [f"{when:%m-%d %H:%M}" for when, *_ in autobackup.files()]

    return at


def test_every_night_and_the_oldest_go(anna, clock):  # noqa: F811
    assert anna.ok("GET", "/backup/auto") | {"folder": ""} == {
        "on": False, "every": 1, "keep": 14, "failed": None, "next": None, "folder": "", "files": [],
    }  # fmt: skip
    assert clock("2026-12-30T15:00") == []
    state = anna.ok("PUT", "/backup/auto", json=ON)
    assert (state["on"], state["next"], state["failed"]) == (True, "2026-12-31T03:00", None)
    assert [f["at"] for f in state["files"]] == ["2026-12-30T15:00"] and state["files"][0]["size"] > 1000
    assert clock("2026-12-31T02:59") == ["12-30 15:00"]
    assert clock("2026-12-31T03:01") == ["12-31 03:01", "12-30 15:00"]
    assert clock("2026-12-31T23:00") == ["12-31 03:01", "12-30 15:00"]
    # The server was off for some nights and only runs again in the evening.
    assert clock("2027-01-04T19:30") == ["01-04 19:30", "12-31 03:01", "12-30 15:00"]
    assert clock("2027-01-05T03:00") == ["01-05 03:00", "01-04 19:30", "12-31 03:01"]


def test_every_week(anna, clock):  # noqa: F811
    assert anna.ok("PUT", "/backup/auto", json=ON | {"every": 7})["next"] == "2027-01-06T03:00"
    assert len(clock("2027-01-06T02:00")) == 1
    assert len(clock("2027-01-06T03:00")) == 2


def test_only_its_own_files_are_deleted(anna, clock):  # noqa: F811
    folder = settings.backup_dir
    folder.mkdir()
    others = ["moneander-2020-01-01.backup", "notes.txt", "moneander-2020-13-01-030000.backup", "x-2020-01-01-030000.backup"]
    for name in others:
        (folder / name).write_text("mine")
    anna.ok("PUT", "/backup/auto", json=ON | {"keep": 1})
    assert clock("2026-12-31T03:00") == ["12-31 03:00"]
    assert {f.name for f in folder.iterdir()} == {*others, "moneander-2026-12-31-030000.backup"}


def test_wrong_clock(anna, clock):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON | {"keep": 1})
    # A small computer without a battery wakes up in the past. The new file stays all the same.
    assert clock("2020-01-01T00:00") == ["01-01 00:00"]
    # And a file from the future does not stop the backups.
    assert clock("2019-01-01T00:00") == ["01-01 00:00"]
    assert autobackup.files()[0][0].year == 2019


def test_fewer_files_take_effect_at_once(anna, clock):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)
    clock("2026-12-31T03:00")
    state = anna.ok("PUT", "/backup/auto", json={"every": 7, "keep": 1})
    assert [f["at"] for f in state["files"]] == ["2026-12-31T03:00"]
    assert (state["every"], state["keep"], state["next"]) == (7, 1, "2027-01-07T03:00")


def test_open_again_with_the_password(anna, conn, tmp_path):  # noqa: F811
    with_bookings(anna, conn)
    [file] = anna.ok("PUT", "/backup/auto", json=ON)["files"]
    assert (settings.backup_dir / file["name"]).stat().st_mode & 0o777 == 0o600
    assert settings.backup_dir.stat().st_mode & 0o777 == 0o700
    answer = anna.get(f"/api/backup/files/{file['name']}")
    assert file["name"] in answer.headers["content-disposition"] and len(answer.content) == file["size"]
    move_house(tmp_path)
    with client() as c:
        assert restore(c, answer.content).status_code == 200
        c.ok("POST", "/login", json={"username": "Anna", "password": PASSWORD})
        assert [t["payee"] for t in c.ok("GET", "/transactions")["items"]] == ["Arzt"]
        # The new server goes on making backups, with the same password.
        assert c.ok("GET", "/backup/auto") | {"folder": "", "next": ""} == {
            "on": True, "every": 1, "keep": 3, "failed": None, "next": "", "folder": "", "files": [],
        }  # fmt: skip
        autobackup.run_due()
        [again] = c.ok("GET", "/backup/auto")["files"]
        assert restore(c, c.get(f"/api/backup/files/{again['name']}").content).status_code == 200


def test_password_is_not_kept(anna, conn):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)
    kept = conn.execute("SELECT value FROM settings WHERE key = 'auto_backup'").fetchone()[0]
    assert SECRET not in kept + json.dumps(security.decrypt(json.loads(kept)["secret"]))
    assert "secret" not in anna.ok("GET", "/backup/auto")


def test_new_password(anna, clock):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)
    clock("2026-12-31T04:00")
    state = anna.ok("PUT", "/backup/auto", json=ON | {"password": "ein anderes Kennwort"})
    new, *_, old = [anna.get(f"/api/backup/files/{f['name']}").content for f in state["files"]]
    assert restore(anna, new).status_code == 400
    assert restore(anna, new, "ein anderes Kennwort").status_code == 200
    anna.ok("POST", "/login", json={"username": "Anna", "password": PASSWORD})
    assert restore(anna, old).status_code == 200


def test_only_for_the_admin(anna, ben):  # noqa: F811
    [file] = anna.ok("PUT", "/backup/auto", json=ON)["files"]
    with client() as stranger:
        for c, status in ((ben, 403), (stranger, 401)):
            c.fails("GET", "/backup/auto", status)
            c.fails("PUT", "/backup/auto", status, json=ON)
            c.fails("DELETE", "/backup/auto", status)
            c.fails("GET", f"/backup/files/{file['name']}", status)
    for name in ("moneander.sqlite", "..%2Fmoneander.sqlite", "%2e%2e%2fmoneander.sqlite", "moneander-2000-01-01-000000.backup"):
        assert anna.get(f"/api/backup/files/{name}").status_code == 404
    assert anna.ok("GET", "/backup/auto")["on"] is True


@pytest.mark.parametrize(
    "change", [{"keep": 0}, {"keep": 100}, {"every": 0}, {"every": 2}, {"password": "kurz"}, {"password": None}]
)
def test_refuses_nonsense(anna, change):  # noqa: F811
    assert anna.put("/api/backup/auto", json=ON | change).status_code in (400, 422)
    assert anna.ok("GET", "/backup/auto")["on"] is False and autobackup.files() == []


def test_switching_off_keeps_the_files(anna, clock):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)
    anna.ok("DELETE", "/backup/auto")
    assert clock("2027-02-01T03:00") == ["12-30 15:00"]
    state = anna.ok("GET", "/backup/auto")
    assert state["on"] is False and len(state["files"]) == 1


@pytest.fixture
def blocked(tmp_path):
    """A folder that cannot be made, because there is a file."""
    settings.own_backup_dir = str(tmp_path / "disk/backups")
    (tmp_path / "disk").write_text("")
    yield tmp_path / "disk"
    settings.own_backup_dir = ""


def test_folder_does_not_work(anna, blocked):  # noqa: F811
    answer = anna.put("/api/backup/auto", json=ON, headers={"Accept-Language": "en"})
    assert answer.status_code == 400 and f"folder {blocked}/backups?" in answer.json()["detail"]
    assert anna.ok("GET", "/backup/auto")["on"] is False
    blocked.unlink()
    assert len(anna.ok("PUT", "/backup/auto", json=ON)["files"]) == 1


def test_trouble_later_on(anna, ben, clock, conn, blocked, monkeypatch):  # noqa: F811
    blocked.unlink()
    anna.ok("PUT", "/backup/auto", json=ON)
    assert anna.ok("GET", "/me")["backup_failed"] is False
    blocked.rename(blocked.with_name("elsewhere"))
    blocked.write_text("")  # the disk is gone

    tries = []
    make = autobackup.backup.create_with
    monkeypatch.setattr(autobackup.backup, "create_with", lambda *a: tries.append(1) or make(*a))
    assert clock("2026-12-31T03:00") == []
    state = anna.ok("GET", "/backup/auto")
    assert state["failed"]["at"] == "2026-12-31T03:00:00" and "Platz" in state["failed"]["text"]
    assert anna.ok("GET", "/me")["backup_failed"] is True
    assert ben.ok("GET", "/me")["backup_failed"] is False  # cannot do anything about it
    for time in ("03:05", "03:59", "04:00", "04:05"):
        clock(f"2026-12-31T{time}")
    assert len(tries) == 2  # once an hour

    blocked.unlink()
    blocked.with_name("elsewhere").rename(blocked)
    assert anna.ok("PUT", "/backup/auto", json={"every": 1, "keep": 3})["failed"] is None  # tries again at once
    assert anna.ok("GET", "/me")["backup_failed"] is False
    assert clock("2026-12-31T04:06") == ["12-31 04:05", "12-30 15:00"]


def test_lost_key(anna, clock):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)
    settings.key_path.unlink()
    security._boxes.cache_clear()
    clock("2026-12-31T03:00")
    assert "Passwort" in anna.ok("GET", "/backup/auto")["failed"]["text"]
    assert anna.ok("PUT", "/backup/auto", json=ON)["failed"] is None


def test_damaged_database_keeps_the_good_backups(anna, clock, conn):  # noqa: F811
    with_bookings(anna, conn)
    anna.ok("PUT", "/backup/auto", json=ON | {"keep": 1})
    [(_, good, _)] = autobackup.files()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    page = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = 'transactions'").fetchone()[0]
    size = conn.execute("PRAGMA page_size").fetchone()[0]
    with open(settings.db_path, "r+b") as f:
        f.seek((page - 1) * size)
        f.write(os.urandom(size))
    clock("2026-12-31T03:00")
    assert [path for _, path, _ in autobackup.files()] == [good]
    assert "beschädigt" in anna.ok("GET", "/backup/auto")["failed"]["text"]
    answer = anna.post("/api/backup", json={"password": SECRET})
    assert answer.status_code == 400 and "beschädigt" in answer.json()["detail"]


def test_scheduler_does_both(monkeypatch):
    from moneander.banking import service

    done = []
    monkeypatch.setattr(service, "run_due", lambda: done.append("banks") or 1 / 0)
    monkeypatch.setattr(service.autobackup, "run_due", lambda: done.append("backup"))
    scheduler = service.Scheduler()
    monkeypatch.setattr(scheduler._stop, "wait", lambda _seconds: len(done) >= 2)
    scheduler._loop()
    assert done == ["banks", "backup"]


def test_no_half_files(anna, clock, monkeypatch):  # noqa: F811
    anna.ok("PUT", "/backup/auto", json=ON)

    def full(path, data):
        path.write_bytes(data[:100])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(autobackup.backup, "write", full)
    assert clock("2026-12-31T03:00") == ["12-30 15:00"]
    assert len(list(settings.backup_dir.iterdir())) == 1
    assert datetime.fromisoformat(anna.ok("GET", "/backup/auto")["failed"]["at"]) > datetime(2026, 12, 30) + timedelta(hours=1)
