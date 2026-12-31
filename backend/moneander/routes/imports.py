"""Files: first a preview, then the user decides where everything goes."""

import json
import secrets
import time
from collections import Counter
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from .. import depots
from ..categorize import engine
from ..config import settings
from ..db import placeholders, tx
from ..importers import actual, extras, files
from ..ingest import ingest, set_balance
from ..texts import tr
from .deps import Conn, User, missing, own_account, own_space, space_ids

router = APIRouter(prefix="/api")

MAX_BYTES = 100 * 1024 * 1024
KEEP_SECONDS = 3600
KEEP_FILES = 5  # per person
_uploads: dict[str, dict] = {}


def _keep(user, kind: str, filename: str, data: bytes) -> str:
    kept = list(_uploads.items())  # several people may upload at the same time
    own = [t for t, u in kept if u["user"] == user["id"]]
    for token in {t for t, u in kept if u["until"] < time.monotonic()} | {*own[: -KEEP_FILES + 1]}:
        _forget(token)
    token = secrets.token_hex(16)
    path = settings.upload_dir / token
    path.touch(mode=0o600)
    path.write_bytes(data)
    _uploads[token] = {
        "user": user["id"], "kind": kind, "name": filename[:200], "path": path,
        "until": time.monotonic() + KEEP_SECONDS,
    }  # fmt: skip
    return token


def _forget(token: str) -> None:
    upload = _uploads.pop(token, None)
    if upload:
        upload["path"].unlink(missing_ok=True)


def forget_all() -> None:
    for token in list(_uploads):
        _forget(token)


def _kept(user, kind: str, token: str) -> tuple[bytes, str]:
    upload = _uploads.get(token)
    if not upload or upload["user"] != user["id"] or upload["kind"] != kind or not upload["path"].exists():
        raise HTTPException(400, "Die Datei ist nicht mehr da. Bitte wähle sie noch einmal aus.")
    return upload["path"].read_bytes(), upload["name"]


def read_upload(file: UploadFile) -> bytes:
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "Die Datei ist größer als 100 MB.")
    return data


def _new_import(conn, user, source: str, filename: str) -> int:
    return conn.execute(
        "INSERT INTO imports (user_id, source, filename) VALUES (?, ?, ?)", (user["id"], source, filename)
    ).lastrowid


def _finish(conn, import_id: int, summary: dict) -> dict:
    conn.execute("UPDATE imports SET summary = ? WHERE id = ?", (json.dumps(summary), import_id))
    return {"import_id": import_id} | summary


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Target(BaseModel):
    action: Literal["create", "link", "skip"]
    account_id: int | None = None
    space_id: int | None = None
    name: Name | None = None
    kind: Literal["giro", "savings", "card", "depot", "cash"] = "giro"


def _checked(conn, user, targets: list) -> list[dict]:
    """Every target that is used, with its space; refuses foreign accounts and spaces."""
    result, linked = [], set()
    for t in targets:
        if t.action == "skip":
            continue
        t = t.model_dump()
        if t["action"] == "link":
            t["space_id"] = own_account(conn, user, t["account_id"])["space_id"]
            if t["account_id"] in linked:
                raise HTTPException(400, "Zwei Konten können nicht in dasselbe Konto importiert werden.")
            linked.add(t["account_id"])
        else:
            own_space(conn, user, t["space_id"])
            if not t["name"]:
                raise HTTPException(400, "Bitte gib jedem neuen Konto einen Namen.")
        result.append(t)
    if not result:
        raise HTTPException(400, "Es ist kein Konto ausgewählt.")
    return result


# --- statements ----------------------------------------------------------------------------


@router.post("/import/file")
def preview_file(file: UploadFile, conn: Conn, user: User):
    data = read_upload(file)
    found = files.read(data)
    mine = space_ids(conn, user)
    accounts = [
        r for r in conn.execute("SELECT id, name, iban, kind, space_id FROM accounts") if r["space_id"] in mine
    ]
    by_iban = {r["iban"]: r["id"] for r in accounts if r["iban"]}
    times = Counter(r["name"].lower() for r in accounts)

    def likely(s: files.Statement) -> int | None:
        """The account with this IBAN, else the only one with this name."""
        name = s.label.removesuffix(" (CSV)").lower()
        same = [r for r in accounts if r["name"].lower() == name and times[name] == 1]
        # Only other apps write names into their files, for banks and brokers the label is ours.
        return by_iban.get(s.iban) or (same[0]["id"] if same and s.source in ("csv", "csv-bankguru") else None)

    return {
        "token": _keep(user, "file", file.filename or "", data),
        "statements": [
            {
                "index": i,
                "label": tr(s.label),
                "iban": s.iban,
                "kind": s.kind,
                "count": len(s.bookings),
                "trades": len(s.trades),
                "from": min((b.date for b in s.bookings + s.trades), default=None),
                "to": max((b.date for b in s.bookings + s.trades), default=None),
                "balance": s.balance,
                "suggestion": likely(s),
                "categories": len({e.category for e in s.extras.values()} - {""}),
                # Banks sort roughly; people who come from another app have sorted themselves.
                "own_categories": s.source in ("csv", "csv-bankguru"),
                "sample": [
                    {"date": b.date, "payee": b.payee or b.purpose, "amount": b.amount} for b in s.bookings[:3]
                ]
                or [
                    {
                        "date": t.date,
                        "payee": f"{t.shares.normalize()!s:.12} × {t.name or t.isin}",
                        "amount": t.amount,
                    }
                    for t in s.trades[:3]
                ],
            }
            for i, s in enumerate(found)
        ],
    }


class FileTarget(Target):
    index: int


class FileCommit(BaseModel):
    token: str
    targets: Annotated[list[FileTarget], Field(max_length=100)]
    categories: bool = False  # take over those of the file


@router.post("/import/file/commit")
def commit_file(body: FileCommit, conn: Conn, user: User):
    data, name = _kept(user, "file", body.token)
    found = files.read(data)
    summary = {"new": 0, "known": 0, "unsure": 0, "trades": 0, "incomplete": False}
    with tx(conn):
        targets = _checked(conn, user, body.targets)
        import_id = _new_import(conn, user, "file", name)
        transfers, accounts = [], {}
        mine = space_ids(conn, user)
        by_name = {
            r["name"]: r["id"]
            for r in conn.execute(f"SELECT id, name FROM accounts WHERE space_id IN ({placeholders(mine)})", mine)
        }
        for t in targets:
            if not 0 <= t["index"] < len(found):
                raise HTTPException(400, "Die Datei hat sich geändert. Bitte wähle sie noch einmal aus.")
            s = found[t["index"]]
            account_id = t["account_id"]
            if s.trades:
                _check_depot(conn, t)
            if t["action"] == "create":
                account_id = conn.execute(
                    "INSERT INTO accounts (space_id, name, kind, iban, in_stats, import_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (t["space_id"], t["name"], t["kind"], s.iban, int(t["kind"] != "depot"), import_id),
                ).lastrowid
            elif s.iban:
                conn.execute("UPDATE accounts SET iban = coalesce(iban, ?) WHERE id = ?", (s.iban, account_id))
            result = ingest(conn, account_id, s.bookings, s.source, import_id)
            accounts[s.label.removesuffix(" (CSV)")] = account_id
            transfers += extras.from_file(conn, s, result.added, t["space_id"], import_id, body.categories)
            if s.balance is not None:
                newest = max((b.date for b in s.bookings), default=str(date.today()))
                set_balance(conn, account_id, s.balance, s.balance_at or newest, import_id)
            if s.trades:
                summary["trades"] += depots.store(conn, account_id, s.trades, import_id)
                depots.rebuild(conn, account_id)
                summary["incomplete"] |= depots.incomplete(conn, account_id)
            summary["new"] += len(result.new)
            summary["known"] += result.known
            summary["unsure"] += result.unsure
        for tx_id, other in transfers:
            engine.link_transfer(conn, tx_id, accounts.get(other) or by_name.get(other), only_new=True)
        answer = _finish(conn, import_id, summary)
    _forget(body.token)
    return answer


def _check_depot(conn, target: dict) -> None:
    if target["action"] == "create":
        target["kind"] = "depot"
        return
    kind = conn.execute("SELECT kind FROM accounts WHERE id = ?", (target["account_id"],)).fetchone()["kind"]
    if kind != "depot":
        raise HTTPException(
            400, "Käufe und Verkäufe gehören in ein Depot. Wähle ein Depot oder lege ein neues an."
        )
    if conn.execute("SELECT 1 FROM bank_accounts WHERE account_id = ?", (target["account_id"],)).fetchone():
        raise HTTPException(400, "Dieses Depot füllt schon deine Bank. Lege für die Datei ein eigenes an.")


# --- Actual --------------------------------------------------------------------------------


@router.post("/import/actual")
def preview_actual(file: UploadFile, conn: Conn, user: User):
    data = read_upload(file)
    return actual.preview(data) | {"token": _keep(user, "actual", file.filename or "", data)}


class ActualTarget(Target):
    id: str


class ActualCommit(BaseModel):
    token: str
    accounts: Annotated[list[ActualTarget], Field(max_length=200)]
    cutoff: date | None = None
    rules: Annotated[list[str], Field(max_length=5000)] = []


@router.post("/import/actual/commit")
def commit_actual(body: ActualCommit, conn: Conn, user: User):
    data, name = _kept(user, "actual", body.token)
    known = {a["id"] for a in actual.preview(data)["accounts"]}
    with tx(conn):
        targets = [t for t in _checked(conn, user, body.accounts) if t["id"] in known]
        import_id = _new_import(conn, user, "actual", name)
        summary = actual.run(
            conn, data, import_id, targets, str(body.cutoff) if body.cutoff else None, set(body.rules)
        )
        answer = _finish(conn, import_id, summary)
    _forget(body.token)
    return answer


# --- history -------------------------------------------------------------------------------


@router.get("/imports")
def imports(conn: Conn, user: User):
    return [
        {k: r[k] for k in ("id", "source", "filename", "created_at", "undone_at")}
        | {"summary": json.loads(r["summary"])}
        for r in conn.execute("SELECT * FROM imports WHERE user_id = ? ORDER BY id DESC", (user["id"],))
    ]


@router.delete("/imports/{import_id}")
def undo_import(import_id: int, conn: Conn, user: User):
    """Removes what the import brought, except bookings that the bank has confirmed since."""
    with tx(conn):
        row = conn.execute(
            "SELECT * FROM imports WHERE id = ? AND user_id = ? AND undone_at IS NULL", (import_id, user["id"])
        ).fetchone()
        if row is None:
            raise missing("Diesen Import")
        conn.execute("DELETE FROM tx_keys WHERE import_id = ?", (import_id,))
        conn.execute(
            """UPDATE transactions SET import_id = NULL WHERE import_id = ?
               AND id IN (SELECT transaction_id FROM tx_keys)""",
            (import_id,),
        )
        # Their other sides count again, except where the user has called them a transfer.
        gone = "SELECT id FROM transactions WHERE import_id = ?1"
        single = conn.execute(
            f"""SELECT id FROM transactions WHERE flow = 'transfer' AND cat_source IS NULL AND id NOT IN ({gone})
                AND (transfer_id IN ({gone}) OR transfer_account_id IN (SELECT id FROM accounts WHERE import_id = ?1))""",
            (import_id,),
        ).fetchall()
        removed = conn.execute("DELETE FROM transactions WHERE import_id = ?", (import_id,)).rowcount
        conn.execute("DELETE FROM rules WHERE import_id = ?", (import_id,))
        conn.execute("DELETE FROM balance_history WHERE import_id = ?", (import_id,))
        filled = conn.execute(
            "SELECT DISTINCT account_id FROM trades WHERE import_id = ?", (import_id,)
        ).fetchall()
        removed += conn.execute("DELETE FROM trades WHERE import_id = ?", (import_id,)).rowcount
        for r in filled:
            depots.rebuild(conn, r["account_id"])
        conn.execute(
            """UPDATE accounts SET (balance, balance_at, balance_import_id) =
                 (SELECT balance, date, import_id FROM balance_history h WHERE h.account_id = accounts.id
                  ORDER BY date DESC LIMIT 1)
               WHERE balance_import_id = ?""",
            (import_id,),
        )
        conn.execute(
            """DELETE FROM accounts WHERE import_id = ? AND id NOT IN (SELECT account_id FROM transactions)
               AND id NOT IN (SELECT account_id FROM bank_accounts WHERE account_id IS NOT NULL)
               AND id NOT IN (SELECT account_id FROM trades)""",
            (import_id,),
        )
        engine.categorize(conn, [r["id"] for r in single])
        conn.execute(
            """DELETE FROM categories WHERE import_id = ?
               AND id NOT IN (SELECT category_id FROM transactions WHERE category_id IS NOT NULL)
               AND id NOT IN (SELECT category_id FROM splits WHERE category_id IS NOT NULL)
               AND id NOT IN (SELECT category_id FROM shares WHERE category_id IS NOT NULL)
               AND id NOT IN (SELECT a.value ->> 'value' FROM rules, json_each(actions) a
                              WHERE a.value ->> 'field' = 'category' AND a.value ->> 'value' IS NOT NULL)""",
            (import_id,),
        )
        conn.execute("UPDATE imports SET undone_at = CURRENT_TIMESTAMP WHERE id = ?", (import_id,))
    return {"removed": removed}
