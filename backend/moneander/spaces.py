"""Spaces: who sees which accounts. Sharing an account means that it lies in a space of these people."""

from .categorize import defaults
from .db import placeholders
from .texts import tr


def create(conn, name: str, users: list[int]) -> int:
    space_id = conn.execute(
        "INSERT INTO spaces (name, shared) VALUES (?, ?)", (name, int(len(users) > 1))
    ).lastrowid
    conn.executemany("INSERT INTO members VALUES (?, ?)", [(space_id, u) for u in users])
    defaults.create_for(conn, space_id)
    return space_id


def of_people(conn, users: set[int], name: str = "") -> int:
    """The space of exactly these people; a new one when there is none yet."""
    found = conn.execute(
        f"""SELECT space_id FROM members GROUP BY space_id
            HAVING count(*) = ? AND sum(user_id IN ({placeholders(users)})) = ? ORDER BY space_id""",
        (len(users), *users, len(users)),
    ).fetchone()
    return found[0] if found else create(conn, name or tr("Gemeinsam"), sorted(users))


def give_everyone_one(conn) -> None:
    """Whoever was taken out of their last space starts again with an empty one of their own."""
    for r in conn.execute("SELECT id FROM users WHERE id NOT IN (SELECT user_id FROM members)").fetchall():
        create(conn, tr("Privat"), [r["id"]])


def fetched_by(conn, space_id: int, account_id: int | None = None) -> dict[int, str]:
    """Whose bank logins feed the accounts here: user -> name."""
    return dict(
        conn.execute(
            """SELECT DISTINCT u.id, u.username FROM accounts a JOIN bank_accounts b ON b.account_id = a.id
               JOIN connections c ON c.id = b.connection_id JOIN users u ON u.id = c.user_id
               WHERE a.space_id = ? AND (? IS NULL OR a.id = ?)""",
            (space_id, account_id, account_id),
        ).fetchall()
    )
