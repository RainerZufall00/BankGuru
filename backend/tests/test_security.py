"""How bank logins are encrypted."""

import json

import pytest
from cryptography.fernet import Fernet
from test_api import anna, client  # noqa: F401
from test_backup import SECRET, make, restore

from moneander import autobackup, security
from moneander.config import settings


def earlier(value: bytes) -> str:
    """As versions before AES-256 have written it, with the same key file."""
    return Fernet(security.read_key()).encrypt(value).decode()


def fill(conn):
    old = {n: earlier(b'{"n": %d}' % n) for n in (1, 2, 3, 4)}
    conn.execute("INSERT INTO connections (user_id, provider, name, secrets, state) VALUES (1, 'fints', 'a', ?, ?)", (old[1], old[2]))
    conn.execute("INSERT INTO connections (user_id, provider, name) VALUES (1, 'fints', 'b')")
    conn.execute("INSERT INTO user_secrets VALUES (1, 'enablebanking', ?)", (old[3],))
    auto = {"every": 7, "keep": 99, "secret": old[4], "failed": None}
    conn.execute("INSERT INTO settings VALUES ('auto_backup', ?)", (json.dumps(auto),))


def stored(conn):
    rows = conn.execute("SELECT secrets, state FROM connections UNION ALL SELECT value, NULL FROM user_secrets").fetchall()
    auto = autobackup.load(conn)
    assert (auto["every"], auto["keep"], auto["failed"]) == (7, 99, None)
    return [value for row in rows for value in row if value] + [auto["secret"]]


def test_aes_256():
    one, two = security.encrypt({"pin": "4711"}), security.encrypt({"pin": "4711"})
    assert one != two and one.startswith("2:")
    assert security.decrypt(one) == security.decrypt(two) == {"pin": "4711"}
    assert security._boxes()[0] is not None and security.decrypt(None) is None
    for broken in (one[:-4], one[:5], "2:", "2:%", one[:20] + ("A" if one[20] != "A" else "B") + one[21:], "gAAAA", "hallo"):
        with pytest.raises(ValueError, match="Schlüssel"):
            security.decrypt(broken)


def test_logins_of_earlier_versions(anna, conn):  # noqa: F811
    fill(conn)
    before = stored(conn)
    assert [security.decrypt(v)["n"] for v in before] == [1, 2, 3, 4]
    with client():  # a start of the server
        pass
    after = stored(conn)
    assert all(v.startswith("2:") for v in after) and [security.decrypt(v)["n"] for v in after] == [1, 2, 3, 4]
    security.renew(conn)
    assert stored(conn) == after


def test_backup_of_an_earlier_version(anna, conn):  # noqa: F811
    fill(conn)
    data = make(anna)
    assert restore(anna, data, SECRET).status_code == 200
    after = stored(conn)
    assert all(v.startswith("2:") for v in after) and [security.decrypt(v)["n"] for v in after] == [1, 2, 3, 4]


def test_start_with_the_wrong_key(anna, conn):  # noqa: F811
    fill(conn)
    before = stored(conn)
    (settings.config_dir / "moneander.key").write_bytes(Fernet.generate_key())
    security._boxes.cache_clear()
    with client() as c:
        c.ok("GET", "/status")
    assert stored(conn) == before  # the right key may come back
