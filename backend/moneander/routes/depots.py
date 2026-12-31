from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import depots
from ..db import tx
from ..ingest import set_balance
from .deps import Conn, User, chosen_spaces, own_account

router = APIRouter(prefix="/api")


@router.get("/wealth")
def wealth(conn: Conn, user: User, space: str = "all", months: Annotated[int | None, Query(ge=1, le=600)] = 24):
    return depots.wealth(conn, chosen_spaces(conn, user, space), months)


class Price(BaseModel):
    price: Annotated[Decimal, Field(gt=0, le=10**9, max_digits=20)]


@router.put("/accounts/{account_id}/holdings/{isin}")
def set_price(account_id: int, isin: str, body: Price, conn: Conn, user: User):
    """Today's price per share, for depots without a connection to the bank."""
    with tx(conn):
        own_account(conn, user, account_id)
        known = conn.execute(
            "SELECT 1 FROM trades WHERE account_id = ? AND isin = ?", (account_id, isin)
        ).fetchone()
        if not known or depots.fetched(conn, account_id):
            raise HTTPException(400, "Für diese Position lässt sich kein Kurs eintragen.")
        conn.execute(
            "INSERT OR REPLACE INTO prices VALUES (?, ?, ?, ?)",
            (account_id, isin, str(date.today()), str(body.price)),
        )
        depots.rebuild(conn, account_id)
    return {"ok": True}


class Value(BaseModel):
    value: Annotated[int, Field(ge=0, le=10**12)]


@router.put("/accounts/{account_id}/value")
def set_value(account_id: int, body: Value, conn: Conn, user: User):
    """What a depot is worth that neither a bank nor a file fills."""
    with tx(conn):
        a = own_account(conn, user, account_id)
        filled = conn.execute(
            "SELECT 1 FROM bank_accounts WHERE account_id = ? UNION SELECT 1 FROM trades WHERE account_id = ?",
            (account_id, account_id),
        ).fetchone()
        if a["kind"] != "depot" or filled:
            raise HTTPException(400, "Der Wert lässt sich nur bei Depots eintragen, die du von Hand führst.")
        set_balance(conn, account_id, body.value, str(date.today()))
    return {"ok": True}
