"""What files from other apps bring along besides the bookings: categories, notes, transfers."""

from ..categorize import defaults
from ..ingest import Booking
from .files import Statement


def categories(conn, wanted: list[tuple], space_id: int, import_id: int, rename: bool = False) -> dict:
    """Maps (id, name, kind) of another app to categories of the space, creating what is missing.

    rename: a default category that means the same and is not in use takes over the user's own name.
    """
    have = [dict(r) for r in conn.execute("SELECT * FROM categories WHERE space_id = ?", (space_id,))]
    result: dict = {}
    used: set[int] = set()
    made: dict[tuple[str, str], int] = {}
    for cid, name, kind in wanted:  # same names first, they must not lose their place to a lookalike
        same = next(
            (
                h
                for h in have
                if h["name"].lower() == name.lower() and (h["kind"] == "income") == (kind == "income")
            ),
            None,
        )
        if same:
            result[cid] = same["id"]
            used.add(same["id"])
    for cid, name, kind in wanted:
        if cid in result:
            continue
        key = defaults.guess_key(name, kind)
        like = next((h for h in have if key in (h["key"], *h["also"].split()) and key and h["id"] not in used), None)
        if like and not rename:
            result[cid] = like["id"]
        elif twin := made.get((name.lower(), kind)):
            result[cid] = twin  # Actual allows the same name in two groups
        elif like and like["import_id"] is None and not _in_use(conn, like["id"]):
            conn.execute("UPDATE categories SET name = ? WHERE id = ?", (name, like["id"]))
            made[name.lower(), kind] = result[cid] = like["id"]
        else:
            made[name.lower(), kind] = result[cid] = conn.execute(
                """INSERT INTO categories (space_id, name, kind, sort, import_id)
                   VALUES (?, ?, ?, 100, ?)""",
                (space_id, name, kind, import_id),
            ).lastrowid
        used.add(result[cid])
    return result


def _in_use(conn, category_id: int) -> bool:
    return bool(conn.execute("SELECT 1 FROM transactions WHERE category_id = ?", (category_id,)).fetchone())


def from_file(
    conn, statement: Statement, added: list[tuple[int, Booking]], space_id: int, import_id: int, sort: bool
) -> list[tuple[int, str]]:
    """Gives the new bookings what the file knows; returns transfers with the name of the other account.

    sort: also take over the categories. A transfer that was recognised between two accounts stays one.
    """
    extras = {id(b): statement.extras[i] for i, b in enumerate(statement.bookings) if i in statement.extras}
    found = [(tx_id, b, extras[id(b)]) for tx_id, b in added if id(b) in extras]
    ids = {}
    if sort:
        amounts: dict[str, list[int]] = {}
        for _, b, e in found:
            if e.category:
                amounts.setdefault(e.category[:80], []).append(b.amount)
        # A refund does not make an income out of a category.
        wanted = [
            (name, name, "income" if sum(a > 0 for a in all_) * 2 > len(all_) else "expense")
            for name, all_ in amounts.items()
        ]
        ids = categories(conn, wanted, space_id, import_id)
    transfers = []
    for tx_id, _, e in found:
        if e.notes:
            conn.execute("UPDATE transactions SET notes = ? WHERE id = ?", (e.notes[:500], tx_id))
        if e.flow == "opening":
            conn.execute(
                """UPDATE transactions SET flow = 'opening', category_id = NULL, cat_source = NULL, rule_id = NULL,
                   cat_reason = '', suggestions = '[]' WHERE id = ?""",
                (tx_id,),
            )
        elif e.flow == "transfer":
            transfers.append((tx_id, e.transfer))
        elif e.category and sort:
            conn.execute(
                """UPDATE transactions SET category_id = ?, cat_source = 'import', rule_id = NULL,
                   cat_reason = 'Aus der Datei übernommen', suggestions = '[]' WHERE id = ? AND flow = 'normal'""",
                (ids[e.category[:80]], tx_id),
            )
    return transfers
