import pytest

from moneander import db, security
from moneander.categorize import defaults, engine
from moneander.config import settings


@pytest.fixture(autouse=True)
def fresh_home(tmp_path):
    settings.data_dir = tmp_path / "data"
    settings.config_dir = tmp_path / "config"
    settings.scheduler = False
    settings.fints_product_id = "TEST"
    settings.allow_insecure_banks = True
    security._boxes.cache_clear()
    engine._models.clear()
    db.init()


@pytest.fixture
def conn():
    c = db.connect()
    yield c
    c.close()


class World:
    """Two people, each with a private space, and one shared space."""

    def __init__(self, conn):
        self.conn = conn
        for name in ("anna", "ben"):
            uid = conn.execute(
                "INSERT INTO users (username, display_name, pw_hash) VALUES (?, ?, 'x')", (name, name.title())
            ).lastrowid
            setattr(self, name, uid)
            setattr(self, f"{name}_space", self.space(f"Privat {name}", uid))
        self.family = self.space("Family", self.anna, self.ben)

    def space(self, name, *users):
        sid = self.conn.execute("INSERT INTO spaces (name, shared) VALUES (?, ?)", (name, len(users) > 1)).lastrowid
        self.conn.executemany("INSERT INTO members VALUES (?, ?)", [(sid, u) for u in users])
        defaults.create_for(self.conn, sid)
        return sid

    def account(self, space, name="Giro", kind="giro", iban=None, in_stats=1):
        return self.conn.execute(
            "INSERT INTO accounts (space_id, name, kind, iban, in_stats) VALUES (?, ?, ?, ?, ?)",
            (space, name, kind, iban, in_stats),
        ).lastrowid

    def category(self, space, name):
        return self.conn.execute(
            "SELECT id FROM categories WHERE space_id = ? AND name = ?", (space, name)
        ).fetchone()["id"]

    def txs(self, account=None):
        return self.conn.execute(
            """SELECT t.*, c.name AS category FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
               WHERE t.deleted = 0 AND (? IS NULL OR account_id = ?) ORDER BY date, t.id""",
            (account, account),
        ).fetchall()


@pytest.fixture
def world(conn):
    return World(conn)
