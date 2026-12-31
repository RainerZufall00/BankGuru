from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from .. import contracts
from ..db import placeholders, tx
from .deps import Conn, User, chosen_spaces, own_transaction

router = APIRouter(prefix="/api")


@router.get("/contracts")
def list_contracts(conn: Conn, user: User, space: str = "all"):
    return contracts.listing(conn, chosen_spaces(conn, user, space))


class Term(BaseModel):
    until: date = Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))
    renews: Literal[0, 1, 3, 6, 12, 24]  # months; 0 = it just ends
    notice: Annotated[int, Field(ge=0, le=365)]
    unit: Literal["days", "weeks", "months"]
    cancelled: bool = False


class Choice(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    months: Literal[1, 2, 3, 6, 12] | None = None  # None = as recognised
    hidden: bool = False
    spread: bool | None = None  # over its months in the statistics; None = leave it as it is
    term: Term | None = None  # when not sent at all, it stays as it is


@router.put("/contracts/{tx_id}")
def change_contract(tx_id: int, body: Choice, conn: Conn, user: User):
    """tx_id is any booking of the contract; with months also one that was not recognised yet."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        old = dict.fromkeys(("spread", *contracts.TERM))
        for c in contracts.find(conn, [t["space_id"]]):
            ids = [r["id"] for r in c.rows]
            if tx_id in ids:
                old |= {k: c.choice[k] for k in old} if c.choice else {}
                conn.executemany("DELETE FROM contract_choices WHERE transaction_id = ?", [(i,) for i in ids])
        new = old | {"name": body.name or None, "months": body.months, "hidden": int(body.hidden)}
        if body.spread is not None:
            new["spread"] = body.spread
        if "term" in body.model_fields_set:
            new |= _term(old, body.term)
        conn.execute("DELETE FROM contract_choices WHERE transaction_id = ?", (tx_id,))
        conn.execute(
            f"INSERT INTO contract_choices (transaction_id, {', '.join(new)}) VALUES (?, {placeholders(list(new))})",
            (tx_id, *new.values()),
        )
        contracts.spread(conn, [t["space_id"]])
    return {"ok": True}


def _term(old: dict, term: Term | None) -> dict:
    new = dict.fromkeys(contracts.TERM)
    if term is None:
        return new
    new |= {
        "term_until": str(term.until),
        "renews": term.renews,
        "notice": term.notice,
        "notice_unit": term.unit,
    }
    same = all(new[k] == old[k] for k in ("term_until", "renews", "notice", "notice_unit"))
    if same:
        new["kept"] = old["kept"]
    if term.cancelled:
        new["cancelled"] = (same and old["cancelled"]) or contracts.term(new)["end"]
    return new


class Decision(BaseModel):
    cancelled: bool  # False = it goes on, do not ask again before the next term


@router.post("/contracts/{tx_id}/decision")
def decide(tx_id: int, body: Decision, conn: Conn, user: User):
    """The answer to a reminder: cancelled, or it may go on."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        for c in contracts.find(conn, [t["space_id"]]):
            if any(r["id"] == tx_id for r in c.rows) and c.choice and (now := contracts.term(c.choice)):
                conn.execute(
                    f"UPDATE contract_choices SET {'cancelled' if body.cancelled else 'kept'} = ? WHERE transaction_id = ?",
                    (now["end"], c.choice["id"]),
                )
                return {"ok": True}
    raise HTTPException(400, "Diesen Vertrag gibt es nicht mehr. Lade die Seite neu.")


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
