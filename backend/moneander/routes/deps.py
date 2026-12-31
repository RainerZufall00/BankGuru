from datetime import date
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from pydantic import Field

from .. import security
from ..db import connect, placeholders

COOKIE = "moneander"
Day = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2100, 12, 31))]


def get_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[object, Depends(get_conn)]


def get_user(request: Request, conn: Conn):
    user = security.session_user(conn, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Bitte melde dich an.")
    return user


User = Annotated[object, Depends(get_user)]


def get_admin(user: User):
    if not user["is_admin"]:
        raise HTTPException(403, "Das darf nur, wer Moneander verwaltet.")
    return user


Admin = Annotated[object, Depends(get_admin)]


def missing(what: str) -> HTTPException:
    # The same answer for "does not exist" and "belongs to someone else".
    return HTTPException(404, f"{what} gibt es nicht.")


def space_ids(conn, user) -> list[int]:
    return [r[0] for r in conn.execute("SELECT space_id FROM members WHERE user_id = ?", (user["id"],))]


def chosen_spaces(conn, user, space: str) -> list[int]:
    """'all' or a single id."""
    mine = space_ids(conn, user)
    if space == "all":
        return mine
    if space not in map(str, mine):
        raise missing("Diesen Bereich")
    return [int(space)]


def own_space(conn, user, space_id) -> int:
    if space_id not in space_ids(conn, user):
        raise missing("Diesen Bereich")
    return space_id


def _own(conn, user, sql: str, item_id: int, what: str):
    mine = space_ids(conn, user)
    row = conn.execute(f"{sql} AND space_id IN ({placeholders(mine)})", (item_id, *mine)).fetchone()
    if row is None:
        raise missing(what)
    return row


def own_account(conn, user, account_id: int):
    return _own(conn, user, "SELECT * FROM accounts WHERE id = ?", account_id, "Dieses Konto")


def own_category(conn, user, category_id: int, space_id: int | None = None):
    row = _own(conn, user, "SELECT * FROM categories WHERE id = ?", category_id, "Diese Kategorie")
    if space_id is not None and row["space_id"] != space_id:
        raise HTTPException(400, "Die Kategorie gehört zu einem anderen Bereich.")
    return row


def own_rule(conn, user, rule_id: int):
    return _own(conn, user, "SELECT * FROM rules WHERE id = ?", rule_id, "Diese Regel")


def own_tag(conn, user, tag_id: int):
    return _own(conn, user, "SELECT * FROM tags WHERE id = ?", tag_id, "Diesen Urlaub oder Tag")


def own_transaction(conn, user, tx_id: int):
    return _own(
        conn,
        user,
        """SELECT * FROM (SELECT t.*, a.space_id FROM transactions t JOIN accounts a ON a.id = t.account_id)
           WHERE id = ? AND deleted = 0""",
        tx_id,
        "Diesen Umsatz",
    )


def own_connection(conn, user, connection_id: int):
    row = conn.execute(
        "SELECT * FROM connections WHERE id = ? AND user_id = ?", (connection_id, user["id"])
    ).fetchone()
    if row is None:
        raise missing("Diesen Bankzugang")
    return row
