from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from .. import contracts
from ..db import tx
from .deps import Conn, User, chosen_spaces, own_transaction

router = APIRouter(prefix="/api")


@router.get("/contracts")
def list_contracts(conn: Conn, user: User, space: str = "all"):
    return contracts.listing(conn, chosen_spaces(conn, user, space))


class Choice(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    months: Literal[1, 2, 3, 6, 12] | None = None  # None = as recognised
    hidden: bool = False
    spread: bool | None = None  # over its months in the statistics; None = leave it as it is


@router.put("/contracts/{tx_id}")
def change_contract(tx_id: int, body: Choice, conn: Conn, user: User):
    """tx_id is any booking of the contract; with months also one that was not recognised yet."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        spread = body.spread
        for c in contracts.find(conn, [t["space_id"]]):
            ids = [r["id"] for r in c.rows]
            if tx_id in ids:
                if spread is None and c.choice:
                    spread = c.choice["spread"]
                conn.executemany("DELETE FROM contract_choices WHERE transaction_id = ?", [(i,) for i in ids])
        conn.execute(
            "INSERT OR REPLACE INTO contract_choices (transaction_id, name, months, hidden, spread) VALUES (?, ?, ?, ?, ?)",
            (tx_id, body.name or None, body.months, int(body.hidden), spread),
        )
        contracts.spread(conn, [t["space_id"]])
    return {"ok": True}


class Spread(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=500)]
    spread: bool


@router.post("/contracts/spread")
def spread_contracts(body: Spread, conn: Conn, user: User):
    """Answers for several contracts at once; ids are their latest bookings."""
    with tx(conn):
        spaces = {own_transaction(conn, user, i)["space_id"] for i in body.ids}
        found = {c.last["id"]: c for c in contracts.find(conn, sorted(spaces))}
        for i in body.ids:
            if i not in found:
                raise HTTPException(400, "Diesen Vertrag gibt es nicht mehr. Lade die Seite neu.")
            chosen = found[i].choice
            conn.execute(
                """INSERT INTO contract_choices (transaction_id, spread) VALUES (?, ?)
                   ON CONFLICT (transaction_id) DO UPDATE SET spread = excluded.spread""",
                (chosen["id"] if chosen else i, int(body.spread)),
            )
        contracts.spread(conn, sorted(spaces))
    return {"ok": True}
