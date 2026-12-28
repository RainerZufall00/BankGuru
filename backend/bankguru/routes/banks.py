"""Bank connections, fetches and the login at Enable Banking."""

import json
import re
import secrets
import time
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from .. import security
from ..banking import enablebanking, service
from ..banking.base import BankError
from ..banking.fints import BANKS
from ..config import settings
from ..db import tx
from ..texts import tr
from .deps import Admin, Conn, User, missing, own_connection

router = APIRouter(prefix="/api")

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _product_id(conn) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = 'fints_product_id'").fetchone()
    return settings.fints_product_id or (row["value"] if row else "")


@router.get("/connections")
def connections(conn: Conn, user: User):
    rows = conn.execute("SELECT * FROM connections WHERE user_id = ? ORDER BY id", (user["id"],)).fetchall()
    fed: dict[int, list] = {}
    for b in conn.execute(
        """SELECT b.*, a.name AS account FROM bank_accounts b LEFT JOIN accounts a ON a.id = b.account_id
           WHERE b.connection_id IN (SELECT id FROM connections WHERE user_id = ?)""",
        (user["id"],),
    ):
        fed.setdefault(b["connection_id"], []).append(
            {k: b[k] for k in ("external_id", "name", "iban", "kind", "account_id", "account")}
        )
    result = []
    for r in rows:
        problem = r["last_error"]
        try:
            has_pin = bool((security.decrypt(r["secrets"]) or {}).get("pin"))
        except ValueError as e:
            has_pin, problem = False, str(e)
        job = service.running_job(r["id"])
        days_left = (date.fromisoformat(r["valid_until"][:10]) - date.today()).days if r["valid_until"] else None
        result.append(
            {k: r[k] for k in ("id", "provider", "name", "last_sync", "valid_until")}
            | {
                "auto": bool(r["auto"]),
                "needs_approval": None if r["needs_approval"] is None else bool(r["needs_approval"]),
                "error": tr(problem or "") or None,
                "has_pin": has_pin,
                "config": json.loads(r["config"]),
                "days_left": days_left,
                "accounts": fed.get(r["id"], []),
                "job_id": job.id if job else None,
            }
        )
    return result


@router.get("/bank-options")
def bank_options(conn: Conn, user: User):
    app = service.user_secret(conn, user["id"], "enablebanking")
    return {
        "fints_banks": [b | {"name": tr(b["name"])} for b in BANKS],
        "fints_product_id": bool(_product_id(conn)),
        "enablebanking": app["app_id"] if app else None,
        "public_url": settings.public_url,
    }


class ProductId(BaseModel):
    value: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9]{0,25}$")]


@router.put("/settings/fints-product-id")
def set_product_id(body: ProductId, conn: Conn, admin: Admin):
    conn.execute("INSERT OR REPLACE INTO settings VALUES ('fints_product_id', ?)", (body.value,))
    return {"ok": True}


class NewConnection(BaseModel):
    provider: Literal["fints", "comdirect", "traderepublic"]
    name: Short
    login: Short
    pin: Short
    save_pin: bool = False
    customer_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    blz: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(\d{8})?$")] = ""
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    client_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    client_secret: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


@router.post("/connections")
def add_connection(body: NewConnection, conn: Conn, user: User):
    """Stores the login. A PIN that shall not be kept is asked for at every fetch instead."""
    config, login = {}, {"login": body.login}
    if body.save_pin:
        login["pin"] = body.pin
    if body.provider == "fints":
        if not _product_id(conn):
            raise HTTPException(400, "Für FinTS fehlt noch die Produkt-ID.")
        if not body.blz:
            raise HTTPException(400, "Bitte gib die Bankleitzahl mit acht Ziffern an.")
        if not body.url.startswith("https://") and not settings.allow_insecure_banks:
            raise HTTPException(400, "Die FinTS-Adresse muss mit https:// beginnen.")
        config = {"blz": body.blz, "url": body.url}
        login["customer_id"] = body.customer_id
    elif body.provider == "traderepublic":
        login["login"] = _phone(body.login)
    else:
        if not body.client_id or not body.client_secret:
            raise HTTPException(400, "Bitte gib Client-ID und Client-Secret aus dem comdirect-Bereich an.")
        login |= {"client_id": body.client_id, "client_secret": body.client_secret}
    new = conn.execute(
        "INSERT INTO connections (user_id, provider, name, config, secrets) VALUES (?, ?, ?, ?, ?)",
        (user["id"], body.provider, body.name, json.dumps(config), security.encrypt(login)),
    ).lastrowid
    return {"id": new, "job": service.start(new, user["id"], pin=body.pin).view()}


def _phone(text: str) -> str:
    number = re.sub(r"[\s/().-]", "", text)
    number = re.sub(r"^00", "+", number)
    number = re.sub(r"^0", "+49", number)
    if not re.fullmatch(r"\+[1-9]\d{6,14}", number):
        raise HTTPException(400, "Bitte gib die Handynummer an, mit der du dich bei Trade Republic anmeldest.")
    return number


class ConnectionChange(BaseModel):
    name: Short | None = None
    auto: bool | None = None
    pin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None  # "" = forget it


@router.patch("/connections/{connection_id}")
def change_connection(connection_id: int, body: ConnectionChange, conn: Conn, user: User):
    with tx(conn):
        row = own_connection(conn, user, connection_id)
        if body.name:
            conn.execute("UPDATE connections SET name = ? WHERE id = ?", (body.name, connection_id))
        if body.pin is not None and row["provider"] != "enablebanking":
            login = security.decrypt(row["secrets"]) or {}
            login.pop("pin", None)
            if body.pin:
                login["pin"] = body.pin
            conn.execute(
                "UPDATE connections SET secrets = ?, last_error = NULL, auto = CASE WHEN ? THEN auto ELSE 0 END "
                "WHERE id = ?",
                (security.encrypt(login), int(bool(body.pin)), connection_id),
            )
            row = own_connection(conn, user, connection_id)
        if body.auto is not None:
            if body.auto and not service.may_run_alone(conn, row):
                raise HTTPException(400, _why_not_alone(row))
            conn.execute("UPDATE connections SET auto = ? WHERE id = ?", (int(body.auto), connection_id))
    return {"ok": True}


def _why_not_alone(row) -> str:
    if row["provider"] in ("comdirect", "traderepublic") or row["needs_approval"]:
        return "Diese Bank verlangt bei jedem Abruf eine Freigabe. Automatisch geht es deshalb nicht."
    if row["needs_approval"] is None:
        return "Rufe das Konto erst einmal selbst ab. Danach ist klar, ob es ohne Freigabe geht."
    return "Für den automatischen Abruf muss die PIN gespeichert sein."


@router.delete("/connections/{connection_id}")
def delete_connection(connection_id: int, conn: Conn, user: User):
    """The accounts and their bookings stay."""
    row = own_connection(conn, user, connection_id)
    if job := service.running_job(connection_id):
        job.cancel()
    conn.execute("DELETE FROM connections WHERE id = ?", (connection_id,))
    if row["provider"] == "enablebanking":
        try:
            app, state = service.user_secret(conn, user["id"], "enablebanking"), security.decrypt(row["state"])
            if app and state:
                enablebanking.call(app, "DELETE", f"/sessions/{state['session_id']}")
        except (BankError, ValueError):
            pass  # the permission ends by itself
    return {"ok": True}


@router.delete("/connections/{connection_id}/accounts/{external_id:path}")
def forget_mapping(connection_id: int, external_id: str, conn: Conn, user: User):
    """The next fetch asks again where this bank account belongs."""
    own_connection(conn, user, connection_id)
    conn.execute(
        "DELETE FROM bank_accounts WHERE connection_id = ? AND external_id = ?", (connection_id, external_id)
    )
    return {"ok": True}


# --- fetches -------------------------------------------------------------------------------


@router.post("/connections/{connection_id}/sync")
def sync(connection_id: int, conn: Conn, user: User):
    own_connection(conn, user, connection_id)
    return service.start(connection_id, user["id"]).view()


def _job(user, job_id: str) -> service.Job:
    job = service.get_job(job_id)
    if job is None or job.user_id != user["id"]:
        raise missing("Diesen Abruf")
    return job


@router.get("/jobs/{job_id}")
def job(job_id: str, user: User):
    return _job(user, job_id).view()


class Answer(BaseModel):
    prompt_id: str
    value: str | dict


@router.post("/jobs/{job_id}/answer")
def answer(job_id: str, body: Answer, user: User):
    if not _job(user, job_id).answer(body.prompt_id, body.value):
        raise HTTPException(409, "Diese Frage ist nicht mehr offen.")
    return {"ok": True}


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: str, user: User):
    _job(user, job_id).cancel()
    return {"ok": True}


# --- Enable Banking ------------------------------------------------------------------------

_logins: dict[str, dict] = {}  # state -> who started which login


def forget_logins() -> None:
    _logins.clear()


class EbApp(BaseModel):
    app_id: Short
    private_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


@router.put("/enablebanking")
def set_eb(body: EbApp, conn: Conn, user: User):
    app = body.model_dump()
    enablebanking.check_key(**app)
    enablebanking.banks(app)  # does the service accept the pair?
    conn.execute(
        "INSERT OR REPLACE INTO user_secrets VALUES (?, 'enablebanking', ?)", (user["id"], security.encrypt(app))
    )
    return {"ok": True}


def _eb_app(conn, user) -> dict:
    app = service.user_secret(conn, user["id"], "enablebanking")
    if not app:
        raise HTTPException(400, "Trage zuerst deine App-ID und den Schlüssel von Enable Banking ein.")
    return app


@router.get("/enablebanking/banks")
def eb_banks(conn: Conn, user: User):
    return enablebanking.banks(_eb_app(conn, user))


class EbStart(BaseModel):
    bank: Short
    max_seconds: int | None = None
    redirect_url: Annotated[str, StringConstraints(pattern=r"^https?://\S+$", max_length=300)]
    connection_id: int | None = None  # renew the permission of an existing connection


@router.post("/enablebanking/start")
def eb_start(body: EbStart, conn: Conn, user: User):
    app = _eb_app(conn, user)
    if body.connection_id:
        own_connection(conn, user, body.connection_id)
    for old in [s for s, v in _logins.items() if v["until"] < time.monotonic()]:
        del _logins[old]
    state = secrets.token_urlsafe(24)
    url, _ = enablebanking.start(app, body.bank, body.max_seconds, state, body.redirect_url)
    if not url.startswith("https://"):
        raise HTTPException(400, "Enable Banking hat eine unerwartete Adresse geschickt.")
    _logins[state] = {
        "user": user["id"], "bank": body.bank, "connection": body.connection_id,
        "max_seconds": body.max_seconds, "until": time.monotonic() + 3600,
    }  # fmt: skip
    return {"url": url}


class EbFinish(BaseModel):
    code: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    state: str


@router.post("/enablebanking/finish")
def eb_finish(body: EbFinish, conn: Conn, user: User):
    login = _logins.get(body.state)
    if not login or login["user"] != user["id"] or login["until"] < time.monotonic():
        raise HTTPException(400, "Diese Anmeldung ist abgelaufen. Bitte verbinde das Konto noch einmal.")
    del _logins[body.state]
    state = enablebanking.finish(_eb_app(conn, user), body.code)
    config = json.dumps({"bank": login["bank"], "max_seconds": login["max_seconds"]})
    values = (config, security.encrypt(state), state["valid_until"])
    if login["connection"]:
        own_connection(conn, user, login["connection"])
        connection_id = login["connection"]
        conn.execute(
            "UPDATE connections SET config = ?, state = ?, valid_until = ?, last_error = NULL WHERE id = ?",
            (*values, connection_id),
        )
    else:
        connection_id = conn.execute(
            """INSERT INTO connections (user_id, provider, name, config, state, valid_until, auto, needs_approval)
               VALUES (?, 'enablebanking', ?, ?, ?, ?, 1, 0)""",
            (user["id"], login["bank"], *values),
        ).lastrowid
    return service.start(connection_id, user["id"]).view()
