"""Holidays, projects and plain tags.

A booking can carry any number of plain tags, but within a space only one holiday or project: its
amount is taken out of the normal month there and must not count twice. A private booking on a
holiday of the family is shared with the family, exactly as if the user had shared it by hand.
"""

from datetime import date, timedelta

from . import contracts
from .categorize.text import words
from .db import placeholders
from .texts import tr

# Card payments reach the account some days after they were made.
LATE_DAYS = 3
# Flights and deposits are paid long before, the rest of the bill or the rental car after.
BEFORE_DAYS, AFTER_DAYS = 365, 60
# Where a booking counts for a tag: in the space of its account, or where it is shared.
_VISIBLE = "t.deleted = 0 AND t.flow = 'normal' AND (a.space_id = g.space_id OR sh.space_id = g.space_id)"
_BOOKINGS = f"""FROM tagged x JOIN tags g ON g.id = x.tag_id JOIN transactions t ON t.id = x.transaction_id
    JOIN accounts a ON a.id = t.account_id LEFT JOIN shares sh ON sh.transaction_id = t.id
    WHERE x.skipped = 0 AND {_VISIBLE}"""


def listing(conn, spaces: list[int]) -> list[dict]:
    """Newest first; the total is what it cost, so refunds and paid back shares lower it."""
    if not spaces:
        return []
    rows = conn.execute(
        f"""SELECT g.*, coalesce(b.total, 0) AS total, coalesce(b.count, 0) AS count, b.first, b.last FROM tags g
            LEFT JOIN (SELECT x.tag_id, -sum(t.amount) AS total, count(*) AS count, min(t.date) AS first,
                         max(t.date) AS last {_BOOKINGS} GROUP BY x.tag_id) b ON b.tag_id = g.id
            WHERE g.space_id IN ({placeholders(spaces)})
            ORDER BY g.separate DESC, coalesce(g.start, b.last, '9') DESC, g.name""",
        spaces,
    )
    return [dict(r) | {"separate": bool(r["separate"])} for r in rows]


def booking_ids(conn, tag_id: int) -> list[int]:
    return [
        r[0]
        for r in conn.execute(f"SELECT t.id {_BOOKINGS} AND g.id = ? ORDER BY t.date DESC, t.id DESC", (tag_id,))
    ]


def by_category(conn, tag_id: int) -> list[dict]:
    rows = conn.execute(
        f"""SELECT name, -sum(amount) AS amount FROM (
              SELECT coalesce(shown_name(sc.key, sc.name), shown_name(c.key, c.name), ?) AS name, coalesce(s.amount, b.amount) AS amount
              FROM (SELECT t.id, t.amount, a.space_id = g.space_id AS own,
                      CASE WHEN a.space_id = g.space_id THEN t.category_id ELSE sh.category_id END AS category_id
                    {_BOOKINGS} AND g.id = ?) b
              LEFT JOIN splits s ON s.transaction_id = b.id AND b.own
              LEFT JOIN categories sc ON sc.id = s.category_id
              LEFT JOIN categories c ON c.id = b.category_id AND s.id IS NULL)
            GROUP BY name HAVING sum(amount) != 0 ORDER BY amount DESC""",
        (tr("Noch offen"), tag_id),
    )
    return [dict(r) for r in rows]


def suggested(conn, tag, mine: list[int]) -> tuple[list[int], list[int]]:
    """Spent during the holiday, and what may belong to it from before and after.

    Leaves out what is paid every month anyway. Looks through the user's own accounts, for a family
    holiday also through the private ones.
    """
    if not tag["start"]:
        return [], []
    first = date.fromisoformat(tag["start"])
    last = date.fromisoformat(tag["end"]) if tag["end"] else date.max - timedelta(days=AFTER_DAYS)
    rows = conn.execute(
        f"""SELECT t.id, t.date, t.payee, t.purpose, c.key FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN shares sh ON sh.transaction_id = t.id LEFT JOIN categories c ON c.id = t.category_id
            WHERE a.space_id IN ({placeholders(mine)}) AND a.kind IN ('giro', 'card', 'cash') AND a.in_stats = 1
              AND t.deleted = 0 AND t.flow = 'normal' AND t.dup_of IS NULL AND t.amount < 0
              AND t.date BETWEEN ? AND ? AND coalesce(c.kind, 'expense') = 'expense'
              AND (a.space_id = ? OR sh.space_id IS NULL OR sh.space_id = ?)
              AND NOT EXISTS (SELECT 1 FROM tagged x JOIN tags g ON g.id = x.tag_id WHERE x.transaction_id = t.id
                AND (g.id = ? OR g.separate = 1 AND x.skipped = 0))
            ORDER BY t.date DESC, t.id DESC""",
        (
            *mine,
            str(first - timedelta(days=BEFORE_DAYS)),
            str(last + timedelta(days=AFTER_DAYS)),
            tag["space_id"],
            tag["space_id"],
            tag["id"],
        ),
    ).fetchall()
    if not rows:
        return [], []
    regular = {r["id"] for c in contracts.find(conn, mine) if not (c.choice or {}).get("hidden") for r in c.rows}
    partners = _partners(conn, tag["id"], mine)
    named = {w for w in words(tag["name"]) if len(w) > 3} - {"urlaub", "reise", "ferien", "projekt"}
    during, around = [], []
    for r in rows:
        if r["id"] in regular:
            continue
        if str(first) <= r["date"] <= str(last + timedelta(days=LATE_DAYS)):
            during.append(r["id"])
        elif (
            r["key"] == "travel"
            or r["payee"].lower() in partners
            or named & {*words(r["payee"]), *words(r["purpose"])}
        ):
            around.append(r["id"])
    return during[:300], around[:50]


def _partners(conn, tag_id: int, mine: list[int]) -> set[str]:
    """Who was paid for this holiday and rarely otherwise: the hotel, but not the supermarket."""
    rows = conn.execute(
        f"""SELECT lower(payee) FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE a.space_id IN ({placeholders(mine)}) AND t.deleted = 0 AND payee != '' GROUP BY 1
            HAVING count(*) <= 5 AND max(t.id IN (SELECT transaction_id FROM tagged WHERE tag_id = ? AND skipped = 0))""",
        (*mine, tag_id),
    )
    return {r[0] for r in rows}


def running(conn, spaces: list[int], mine: list[int]) -> list[dict]:
    """Holidays with bookings waiting to be looked at: planned, on, or over for a while."""
    today = date.today()
    if not spaces:
        return []
    rows = conn.execute(
        f"""SELECT * FROM tags WHERE space_id IN ({placeholders(spaces)}) AND separate = 1 AND start <= ?
              AND (end IS NULL OR end >= ?) ORDER BY start DESC""",
        (*spaces, str(today + timedelta(days=BEFORE_DAYS)), str(today - timedelta(days=AFTER_DAYS))),
    ).fetchall()
    found = [{"id": r["id"], "name": r["name"], "count": sum(map(len, suggested(conn, r, mine)))} for r in rows]
    return [f for f in found if f["count"]]


def add(conn, tag, t, user_id: int) -> None:
    """t is an ordinary booking of the user, or one that is shared with the tag's space."""
    share = conn.execute("SELECT space_id FROM shares WHERE transaction_id = ?", (t["id"],)).fetchone()
    if t["space_id"] != tag["space_id"] and (share is None or share["space_id"] != tag["space_id"]):
        if share:
            raise ValueError("Dieser Umsatz ist schon für einen anderen Bereich freigegeben.")
        conn.execute(
            "INSERT INTO shares (transaction_id, space_id, category_id, user_id, for_tag) VALUES (?, ?, ?, ?, 1)",
            (t["id"], tag["space_id"], _same_category(conn, t["category_id"], tag["space_id"]), user_id),
        )
    if tag["separate"]:
        conn.execute(
            """DELETE FROM tagged WHERE transaction_id = ? AND skipped = 0
               AND tag_id IN (SELECT id FROM tags WHERE space_id = ? AND separate = 1)""",
            (t["id"], tag["space_id"]),
        )
    conn.execute("INSERT OR REPLACE INTO tagged VALUES (?, ?, 0)", (t["id"], tag["id"]))


def _same_category(conn, category_id: int | None, space_id: int) -> int | None:
    row = conn.execute(
        """SELECT n.id FROM categories o JOIN categories n ON n.space_id = ? AND n.kind = o.kind
             AND (n.key = o.key OR n.name = o.name)
           WHERE o.id = ? ORDER BY n.key IS o.key DESC LIMIT 1""",
        (space_id, category_id),
    ).fetchone()
    return row and row["id"]


def end_shares(conn, space_id: int) -> None:
    """What was shared only for a holiday or tag is private again when it is not there any more."""
    conn.execute(
        """DELETE FROM shares WHERE space_id = ? AND for_tag = 1 AND NOT EXISTS (
             SELECT 1 FROM tagged x JOIN tags g ON g.id = x.tag_id
             WHERE x.transaction_id = shares.transaction_id AND x.skipped = 0 AND g.space_id = shares.space_id)""",
        (space_id,),
    )


def tidy(conn, tx_id: int) -> None:
    """Takes away the tags of spaces that can no longer see this booking."""
    conn.execute(
        f"""DELETE FROM tagged WHERE transaction_id = ? AND NOT EXISTS (
              SELECT 1 FROM tags g JOIN transactions t ON t.id = tagged.transaction_id
              JOIN accounts a ON a.id = t.account_id LEFT JOIN shares sh ON sh.transaction_id = t.id
              WHERE g.id = tagged.tag_id AND {_VISIBLE})""",
        (tx_id,),
    )


def separate_names(conn, spaces: list[int]) -> dict[int, tuple[int, str]]:
    """booking -> the holiday or project it belongs to, seen from these spaces.

    That can be one of another space, when the booking was paid here and shared with it.
    """
    if not spaces:
        return {}
    marks = placeholders(spaces)
    rows = conn.execute(
        f"""SELECT t.id, g.id AS tag, g.name {_BOOKINGS} AND g.separate = 1
              AND (g.space_id IN ({marks}) OR a.space_id IN ({marks}))
            ORDER BY g.space_id IN ({marks}), g.id DESC""",
        [*spaces] * 3,
    )
    return {r["id"]: (r["tag"], r["name"]) for r in rows}
