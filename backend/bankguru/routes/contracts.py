from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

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


@router.put("/contracts/{tx_id}")
def change_contract(tx_id: int, body: Choice, conn: Conn, user: User):
    """tx_id is any booking of the contract; with months also one that was not recognised yet."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        for c in contracts.find(conn, [t["space_id"]]):
            ids = [r["id"] for r in c.rows]
            if tx_id in ids:
                conn.executemany("DELETE FROM contract_choices WHERE transaction_id = ?", [(i,) for i in ids])
        conn.execute(
            "INSERT OR REPLACE INTO contract_choices VALUES (?, ?, ?, ?)",
            (tx_id, body.name or None, body.months, int(body.hidden)),
        )
    return {"ok": True}
