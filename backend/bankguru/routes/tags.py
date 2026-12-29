"""Holidays, projects and tags."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from .. import stats, tags
from ..db import placeholders, tx
from .deps import Conn, Day, User, chosen_spaces, missing, own_space, own_tag, space_ids
from .money import _items

router = APIRouter(prefix="/api")

Ids = Annotated[list[int], Field(max_length=500)]


class Tag(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    separate: bool = False
    start: Day | None = None
    end: Day | None = None


class NewTag(Tag):
    space_id: int


def _values(body: Tag) -> tuple:
    if body.end and not body.start:
        raise HTTPException(400, "Zu einem letzten Tag gehört auch ein erster.")
    if body.end and body.end < body.start:
        raise HTTPException(400, "Der letzte Tag liegt vor dem ersten.")
    if body.start and not body.separate:
        raise HTTPException(400, "Einen Zeitraum haben nur Urlaube und Projekte.")
    return body.name, int(body.separate), body.start and str(body.start), body.end and str(body.end)


def _unique(conn, sql: str, args: tuple):
    try:
        return conn.execute(sql, args)
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Diesen Namen gibt es hier schon.") from None


@router.get("/tags")
def list_tags(conn: Conn, user: User, space: str = "all"):
    return tags.listing(conn, chosen_spaces(conn, user, space))


@router.post("/tags")
def add_tag(body: NewTag, conn: Conn, user: User):
    own_space(conn, user, body.space_id)
    sql = "INSERT INTO tags (name, separate, start, end, space_id) VALUES (?, ?, ?, ?, ?)"
    return {"id": _unique(conn, sql, (*_values(body), body.space_id)).lastrowid}


@router.get("/tags/{tag_id}")
def show_tag(tag_id: int, conn: Conn, user: User):
    row = own_tag(conn, user, tag_id)
    mine = space_ids(conn, user)
    during, around = tags.suggested(conn, row, mine)
    tag = next(t for t in tags.listing(conn, [row["space_id"]]) if t["id"] == tag_id)
    return tag | {
        "categories": tags.by_category(conn, tag_id),
        "items": _items(conn, user, tags.booking_ids(conn, tag_id), mine),
        "suggested": _items(conn, user, during, mine),
        "around": _items(conn, user, around, mine),
    }


@router.put("/tags/{tag_id}")
def change_tag(tag_id: int, body: Tag, conn: Conn, user: User):
    with tx(conn):
        old = own_tag(conn, user, tag_id)
        values = _values(body)
        if body.separate and not old["separate"]:
            # Only one of them per booking, or its amount would be in two places.
            clash = conn.execute(
                """SELECT count(*) FROM tagged x JOIN tagged y ON y.transaction_id = x.transaction_id AND y.skipped = 0
                   JOIN tags g ON g.id = y.tag_id AND g.separate = 1 AND g.space_id = ?
                   WHERE x.tag_id = ? AND x.skipped = 0""",
                (old["space_id"], tag_id),
            ).fetchone()[0]
            if clash:
                raise HTTPException(
                    400, "Einige dieser Umsätze gehören schon zu einem anderen Urlaub oder Projekt."
                )
        _unique(conn, "UPDATE tags SET name = ?, separate = ?, start = ?, end = ? WHERE id = ?", (*values, tag_id))
    return {"ok": True}


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: int, conn: Conn, user: User):
    """The bookings stay and count in their categories again."""
    with tx(conn):
        space_id = own_tag(conn, user, tag_id)["space_id"]
        conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
        tags.end_shares(conn, space_id)
    return {"ok": True}


class Bookings(BaseModel):
    add: Ids = []
    skip: Ids = []  # do not suggest them any more
    remove: Ids = []


@router.post("/tags/{tag_id}/bookings")
def change_bookings(tag_id: int, body: Bookings, conn: Conn, user: User):
    with tx(conn):
        tag = own_tag(conn, user, tag_id)
        found = _usable(conn, user, tag, {*body.add, *body.skip, *body.remove})
        for tx_id in body.add:
            t = found[tx_id]
            if t["flow"] != "normal":
                raise HTTPException(400, "Umbuchungen gehören zu keinem Urlaub oder Tag.")
            try:
                tags.add(conn, tag, t, user["id"])
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
        # Taken out by hand is also a no to suggesting it again.
        for tx_id in {*body.skip, *body.remove}:
            conn.execute("INSERT OR REPLACE INTO tagged VALUES (?, ?, 1)", (tx_id, tag_id))
        tags.end_shares(conn, tag["space_id"])
    return {"ok": True}


def _usable(conn, user, tag, ids: set[int]) -> dict:
    """The user's own bookings and those that are shared with the space of the tag."""
    mine = space_ids(conn, user)
    rows = conn.execute(
        f"""SELECT t.*, a.space_id FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN shares sh ON sh.transaction_id = t.id
            WHERE t.id IN ({placeholders(ids)}) AND t.deleted = 0
              AND (a.space_id IN ({placeholders(mine)}) OR sh.space_id = ? AND {stats.SHARED})""",
        (*ids, *mine, tag["space_id"]),
    )
    found = {r["id"]: r for r in rows}
    if len(found) < len(ids):
        raise missing("Diesen Umsatz")
    return found
