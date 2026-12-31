"""Overview, transactions, categories, rules and accounts."""

import json
import re
import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from .. import contracts, spaces, stats, tags
from ..banking import service
from ..categorize import defaults, engine, rules
from ..db import placeholders, tx
from ..ingest import set_balance
from ..texts import language, pick, tr
from .deps import (
    Conn,
    Day,
    User,
    chosen_spaces,
    missing,
    own_account,
    own_category,
    own_rule,
    own_space,
    own_transaction,
    space_ids,
)
from .people import known_users

router = APIRouter(prefix="/api")

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Month = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
Kind = Literal["giro", "savings", "card", "depot", "cash"]
Cents = Annotated[int, Field(ge=-(10**12), le=10**12)]


# --- overview ------------------------------------------------------------------------------


@router.get("/overview")
def overview(conn: Conn, user: User, space: str = "all", month: Month | None = None):
    spaces = chosen_spaces(conn, user, space)
    month = month or str(date.today())[:7]
    first, last = stats.month_range(conn, spaces)
    review, count = _review(conn, user, spaces)
    found = stats.overview(conn, spaces, month)
    now = {"coming": [], "forecast": None, "deadlines": [], "banks": []}
    if month == str(date.today())[:7]:
        regular = contracts.find(conn, spaces)
        due = contracts.coming(conn, spaces, regular, space_ids(conn, user))
        now = {
            "coming": due,
            "forecast": contracts.forecast(found, due),
            "deadlines": contracts.deadlines(regular),
            "banks": service.problems(conn, user["id"]),
        }
    return (
        found
        | now
        | {
            "shifted": _items(conn, user, found["shifted"], spaces),
            "limits": stats.limits(conn, spaces, month),
            "trips": tags.running(conn, spaces, space_ids(conn, user)),
            "first_month": first,
            "last_month": last,
            "review": review,
            "review_count": count,
        }
    )


@router.get("/overview/group")
def overview_group(
    conn: Conn,
    user: User,
    month: Month,
    side: Literal["income", "expense", "saving"],
    name: str,
    space: str = "all",
    tag: int | None = None,
):
    spaces = chosen_spaces(conn, user, space)
    found = stats.group_lines(conn, spaces, month, side, name, tag)
    items = {t["id"]: t for t in _items(conn, user, list({x.tx_id for x in found}), spaces)}
    # A split booking shows up with the part that belongs here.
    return [items[x.tx_id] | {"shown_amount": x.amount} for x in found]


def _review(conn, user, spaces: list[int], limit: int = 5) -> tuple[list[dict], int]:
    if not spaces:
        return [], 0
    where = f"""FROM transactions t JOIN accounts a ON a.id = t.account_id
        WHERE a.space_id IN ({placeholders(spaces)}) AND {engine.needs_review_sql()}"""
    count = conn.execute(f"SELECT count(*) {where}", spaces).fetchone()[0]
    ids = [
        r[0] for r in conn.execute(f"SELECT t.id {where} ORDER BY t.date DESC, t.id DESC LIMIT {limit}", spaces)
    ]
    return _items(conn, user, ids), count


# --- transactions --------------------------------------------------------------------------


def _items(conn, user, ids: list[int], spaces: list[int] | None = None) -> list[dict]:
    """Transactions as the interface needs them, in the order of ids.

    Seen from spaces that its account does not belong to, a shared one shows only what was shared.
    """
    if not ids:
        return []
    marks = placeholders(ids)
    rows = conn.execute(
        f"""SELECT t.*, a.name AS account, a.space_id, shown_name(c.key, c.name) AS category, ta.name AS transfer_account,
               d.date AS dup_date, d.payee AS dup_payee, d.purpose AS dup_purpose, {engine.needs_review_sql()} AS open,
               sh.space_id AS share_space, ss.name AS share_space_name, sh.category_id AS share_category_id,
               shown_name(sc.key, sc.name) AS share_category, su.username AS share_user,
               EXISTS (SELECT 1 FROM members m WHERE m.space_id = a.space_id AND m.user_id = ?) AS mine
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN accounts ta ON ta.id = t.transfer_account_id
              AND ta.space_id IN (SELECT space_id FROM members WHERE user_id = ?) -- private accounts of others stay nameless
            LEFT JOIN transactions d ON d.id = t.dup_of
            LEFT JOIN shares sh ON sh.transaction_id = t.id AND t.flow = 'normal'
            LEFT JOIN spaces ss ON ss.id = sh.space_id
            LEFT JOIN categories sc ON sc.id = sh.category_id
            LEFT JOIN users su ON su.id = sh.user_id
            WHERE t.id IN ({marks})""",
        (user["id"], user["id"], *ids),
    ).fetchall()
    splits: dict[int, list] = {}
    for s in conn.execute(
        f"""SELECT s.*, shown_name(c.key, c.name) AS category FROM splits s LEFT JOIN categories c ON c.id = s.category_id
            WHERE s.transaction_id IN ({marks}) ORDER BY s.id""",
        ids,
    ):
        splits.setdefault(s["transaction_id"], []).append(
            {"category_id": s["category_id"], "category": s["category"], "amount": s["amount"], "note": s["note"]}
        )
    labels: dict[int, list] = {}
    for g in conn.execute(
        f"""SELECT x.transaction_id, g.id, g.name, g.space_id, g.separate FROM tagged x JOIN tags g ON g.id = x.tag_id
            JOIN members m ON m.space_id = g.space_id AND m.user_id = ?
            WHERE x.skipped = 0 AND x.transaction_id IN ({marks}) ORDER BY g.separate DESC, g.name""",
        (user["id"], *ids),
    ):
        labels.setdefault(g["transaction_id"], []).append(
            {"id": g["id"], "name": g["name"], "space_id": g["space_id"], "separate": bool(g["separate"])}
        )
    popular = {s: _popular(conn, s) for s in {r["space_id"] for r in rows if r["open"]}}
    shown = (
        "id", "date", "amount", "payee", "raw_payee", "purpose", "notes", "counter_iban", "booking_text",
        "source", "account_id", "account", "space_id", "category_id", "category", "cat_source", "cat_reason",
        "flow", "transfer_account", "spread",
    )  # fmt: skip
    # Told anew, because a rule's text depends on the language.
    known = {s: engine.names(conn, s) for s in {r["space_id"] for r in rows if r["rule_id"]}}
    reasons = {
        rule["id"]: f"{pick('Regel', 'Rule')}: {rules.describe(engine.rule_dict(rule), known[rule['space_id']])}"
        for rule in conn.execute(
            f"SELECT * FROM rules WHERE id IN (SELECT rule_id FROM transactions WHERE id IN ({marks}))", ids
        )
        if rule["space_id"] in known
    }
    result = {}
    for r in rows:
        if spaces is not None and r["space_id"] not in spaces:
            result[r["id"]] = dict.fromkeys(shown) | {
                "id": r["id"], "date": r["date"], "amount": r["amount"], "payee": r["payee"], "flow": "normal",
                "raw_payee": "", "purpose": "", "notes": "", "cat_reason": "", "account": tr("Freigegeben"),
                "space_id": r["share_space"], "category_id": r["share_category_id"], "category": r["share_category"],
                "open": False, "splits": [], "suggestions": [], "share": None,
                "shared": {"by": r["share_user"], "mine": bool(r["mine"])}, "spread": r["spread"],
            }  # fmt: skip
            continue
        item = {k: r[k] for k in shown} | {"cat_reason": reasons.get(r["rule_id"]) or tr(r["cat_reason"])}
        item |= {"open": bool(r["open"]), "splits": splits.get(r["id"], [])}
        item["shared"] = item["share"] = None
        if r["share_space"]:
            item["share"] = {
                "space_id": r["share_space"], "space": r["share_space_name"],
                "category_id": r["share_category_id"], "category": r["share_category"],
            }  # fmt: skip
        item["suggestions"] = []
        if r["open"]:
            names = popular[r["space_id"]]
            wanted = [c for c in json.loads(r["suggestions"]) if c in names["all"]]
            wanted += [c for c in names["income" if r["amount"] > 0 else "expense"] if c not in wanted]
            item["suggestions"] = [{"id": c, "name": names["all"][c]} for c in wanted[:3]]
        if r["dup_of"]:
            item["duplicate"] = {"date": r["dup_date"], "payee": r["dup_payee"], "purpose": r["dup_purpose"]}
        result[r["id"]] = item
    for tx_id, item in result.items():
        item["tags"] = labels.get(tx_id, [])
    return [result[i] for i in ids if i in result]


def _popular(conn, space_id: int) -> dict:
    """Categories by how often they are used, to fill up the suggestions."""
    rows = conn.execute(
        """SELECT c.id, shown_name(c.key, c.name) AS name, c.kind, count(t.id) AS n FROM categories c
           LEFT JOIN transactions t ON t.category_id = c.id AND t.deleted = 0
           WHERE c.space_id = ? AND c.hidden = 0 GROUP BY c.id ORDER BY n DESC, c.sort, c.id""",
        (space_id,),
    ).fetchall()
    return {
        "all": {r["id"]: r["name"] for r in rows},
        "expense": [r["id"] for r in rows if r["kind"] == "expense"],
        "income": [r["id"] for r in rows if r["kind"] == "income"],
    }


@router.get("/transactions")
def transactions(
    conn: Conn,
    user: User,
    space: str = "all",
    q: Annotated[str, Query(max_length=100)] = "",
    show: Literal["all", "open", "income"] = "all",
    account: int | None = None,
    category: int | None = None,
    month: Month | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 60,
):
    spaces = chosen_spaces(conn, user, space)
    if not spaces:
        return {"items": [], "total": 0, "sum": 0, "open": 0}
    marks = placeholders(spaces)
    # What someone shared can be found by what is visible of it, never by its private text or account.
    rows = f"""(SELECT t.*, 1 AS own FROM transactions t JOIN accounts a ON a.id = t.account_id
          WHERE a.space_id IN ({marks}) AND t.deleted = 0
        UNION ALL
        SELECT t.*, 0 FROM shares sh JOIN transactions t ON t.id = sh.transaction_id
          JOIN accounts a ON a.id = t.account_id
          WHERE sh.space_id IN ({marks}) AND a.space_id NOT IN ({marks}) AND {stats.SHARED})"""
    cat = "CASE t.own WHEN 1 THEN t.category_id ELSE sh.category_id END"
    where, args = ["1"], [*spaces] * 3
    if show == "open":
        where.append(f"t.own = 1 AND {engine.needs_review_sql()}")
    elif show == "income":
        where.append("t.amount > 0 AND t.flow = 'normal'")
    if account:
        where.append("t.own = 1 AND t.account_id = ?")
        args.append(account)
    if category:
        where.append(
            f"""({cat} = ? OR t.own = 1 AND EXISTS
                 (SELECT 1 FROM splits s WHERE s.transaction_id = t.id AND s.category_id = ?))"""
        )
        args += [category, category]
    if month:
        where.append("substr(t.date, 1, 7) = ?")
        args.append(month)
    for word in q.split():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        fields = ["t.raw_payee", "t.purpose", "t.notes"]
        parts = [f"{f} LIKE ? ESCAPE '\\'" for f in ("t.payee", "shown_name(c.key, c.name)")]
        parts += [f"t.own = 1 AND {f} LIKE ? ESCAPE '\\'" for f in fields]
        parts.append(
            f"""EXISTS (SELECT 1 FROM tagged x JOIN tags g ON g.id = x.tag_id WHERE x.transaction_id = t.id
                AND x.skipped = 0 AND g.space_id IN ({marks}) AND g.name LIKE ? ESCAPE '\\')"""
        )
        args += [*[like] * (len(parts) - 1), *spaces, like]
        number = word.translate(str.maketrans(",.", ".,")) if language() == "en" else word
        number = re.sub(r"^(-?\d+)\.(\d{1,2})$", r"\1,\2", number)  # "12.5" is never a thousand
        if len(number) < 16 and re.fullmatch(r"-?[\d.]+(,\d{1,2})?", number):  # "54,23" finds the amount
            parts.append("abs(t.amount) = ?" if "," in number else "abs(t.amount) / 100 = ?")
            euros, _, cents = number.lstrip("-").replace(".", "").partition(",")
            args.append(int(euros or 0) * 100 + int(cents.ljust(2, "0")) if cents else int(euros or 0))
        where.append(f"({' OR '.join(parts)})")
    source = f"""FROM {rows} t JOIN accounts a ON a.id = t.account_id
        LEFT JOIN shares sh ON sh.transaction_id = t.id
        LEFT JOIN categories c ON c.id = {cat} WHERE {" AND ".join(where)}"""
    total, amount = conn.execute(f"SELECT count(*), coalesce(sum(t.amount), 0) {source}", args).fetchone()
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT t.id {source} ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?", [*args, limit, offset]
        )
    ]
    _, still_open = _review(conn, user, spaces, limit=0)
    return {"items": _items(conn, user, ids, spaces), "total": total, "sum": amount, "open": still_open}


@router.get("/transactions/{tx_id}")
def transaction(tx_id: int, conn: Conn, user: User):
    mine = space_ids(conn, user)
    if conn.execute(
        f"""SELECT 1 FROM shares sh JOIN transactions t ON t.id = sh.transaction_id JOIN accounts a ON a.id = t.account_id
            WHERE t.id = ? AND sh.space_id IN ({placeholders(mine)}) AND a.space_id NOT IN ({placeholders(mine)})
              AND {stats.SHARED}""",
        (tx_id, *mine, *mine),
    ).fetchone():
        return _items(conn, user, [tx_id], mine)[0]
    own_transaction(conn, user, tx_id)
    return _items(conn, user, [tx_id])[0] | {"reserves": stats.reserves(conn, tx_id)}


class Split(BaseModel):
    category_id: int
    amount: Cents
    note: Text = ""


class TxChange(BaseModel):
    """Only the fields that are sent are changed."""

    category_id: int | None = None
    payee: Name | None = None
    notes: Text | None = None
    splits: Annotated[list[Split], Field(max_length=20)] | None = None
    transfer: bool | None = None
    transfer_account_id: int | None = None
    duplicate: bool | None = None
    reserves: bool | None = None  # only moved, not saved from this month's money


@router.patch("/transactions/{tx_id}")
def change_transaction(tx_id: int, body: TxChange, conn: Conn, user: User):
    sent = body.model_fields_set
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        if body.duplicate:
            _remove(conn, tx_id)
            return {"deleted": True}
        if "duplicate" in sent:
            conn.execute("UPDATE transactions SET dup_of = NULL WHERE id = ?", (tx_id,))
        if body.payee is not None:
            conn.execute("UPDATE transactions SET payee = ? WHERE id = ?", (body.payee, tx_id))
        if body.notes is not None:
            conn.execute("UPDATE transactions SET notes = ? WHERE id = ?", (body.notes, tx_id))
        if body.reserves is not None:
            mine = space_ids(conn, user)
            conn.execute(
                f"""UPDATE transactions SET shifted = ? WHERE id IN (?, ?) AND account_id IN
                    (SELECT id FROM accounts WHERE space_id IN ({placeholders(mine)}))""",
                (int(body.reserves), tx_id, t["transfer_id"], *mine),
            )
        if body.transfer:
            if body.transfer_account_id:
                own_account(conn, user, body.transfer_account_id)
                if body.transfer_account_id == t["account_id"]:
                    raise HTTPException(400, "Eine Umbuchung braucht zwei verschiedene Konten.")
            _clear(conn, tx_id)
            conn.execute("DELETE FROM shares WHERE transaction_id = ?", (tx_id,))
            conn.execute("DELETE FROM tagged WHERE transaction_id = ?", (tx_id,))
            engine.link_transfer(conn, tx_id, body.transfer_account_id)
            conn.execute(
                "UPDATE transactions SET cat_source = 'manual', cat_reason = 'Von dir als Umbuchung markiert' "
                "WHERE id = ?",
                (tx_id,),
            )
        elif body.transfer is False and t["flow"] == "transfer":
            _clear(conn, tx_id)
        elif "category_id" in sent:
            _clear(conn, tx_id)
            if body.category_id is not None:
                own_category(conn, user, body.category_id, t["space_id"])
                conn.execute(
                    """UPDATE transactions SET category_id = ?, cat_source = 'manual',
                       cat_reason = 'Von dir eingeordnet' WHERE id = ?""",
                    (body.category_id, tx_id),
                )
        elif body.splits:
            if sum(s.amount for s in body.splits) != t["amount"]:
                raise HTTPException(400, "Die Teile ergeben zusammen nicht den Betrag des Umsatzes.")
            for s in body.splits:
                own_category(conn, user, s.category_id, t["space_id"])
            _clear(conn, tx_id)
            conn.executemany(
                "INSERT INTO splits (transaction_id, category_id, amount, note) VALUES (?, ?, ?, ?)",
                [(tx_id, s.category_id, s.amount, s.note) for s in body.splits],
            )
            conn.execute(
                "UPDATE transactions SET cat_source = 'manual', cat_reason = 'Von dir aufgeteilt' WHERE id = ?",
                (tx_id,),
            )
    return _items(conn, user, [tx_id])[0] | {"reserves": stats.reserves(conn, tx_id)}


class Share(BaseModel):
    space_id: int
    category_id: int


@router.put("/transactions/{tx_id}/share")
def share(tx_id: int, body: Share, conn: Conn, user: User):
    """Lets a booking count in another space. Its members see day, name and amount, nothing else."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        own_space(conn, user, body.space_id)
        if body.space_id == t["space_id"]:
            raise HTTPException(400, "Der Umsatz gehört schon zu diesem Bereich.")
        if t["flow"] != "normal":
            raise HTTPException(400, "Umbuchungen lassen sich nicht freigeben.")
        own_category(conn, user, body.category_id, body.space_id)
        conn.execute(
            """INSERT INTO shares (transaction_id, space_id, category_id, user_id) VALUES (?, ?, ?, ?)
               ON CONFLICT (transaction_id) DO UPDATE
               SET space_id = excluded.space_id, category_id = excluded.category_id, for_tag = 0""",
            (tx_id, body.space_id, body.category_id, user["id"]),
        )
        tags.tidy(conn, tx_id)
    return _items(conn, user, [tx_id])[0]


@router.delete("/transactions/{tx_id}/share")
def unshare(tx_id: int, conn: Conn, user: User):
    with tx(conn):
        own_transaction(conn, user, tx_id)
        conn.execute("DELETE FROM shares WHERE transaction_id = ?", (tx_id,))
        tags.tidy(conn, tx_id)
    return {"ok": True}


class ShareCategory(BaseModel):
    category_id: int


@router.patch("/shares/{tx_id}")
def change_share(tx_id: int, body: ShareCategory, conn: Conn, user: User):
    """The members of the other space may sort it as well."""
    with tx(conn):
        row = conn.execute("SELECT space_id FROM shares WHERE transaction_id = ?", (tx_id,)).fetchone()
        if row is None or row["space_id"] not in space_ids(conn, user):
            raise missing("Diesen Umsatz")
        own_category(conn, user, body.category_id, row["space_id"])
        conn.execute("UPDATE shares SET category_id = ? WHERE transaction_id = ?", (body.category_id, tx_id))
    return {"ok": True}


def _clear(conn, tx_id: int) -> None:
    """Back to undecided; a linked counterpart loses its link, too."""
    conn.execute("DELETE FROM splits WHERE transaction_id = ?", (tx_id,))
    conn.execute("UPDATE transactions SET transfer_id = NULL, shifted = NULL WHERE transfer_id = ?", (tx_id,))
    conn.execute(
        """UPDATE transactions SET category_id = NULL, cat_source = NULL, cat_reason = '', rule_id = NULL,
           transfer_account_id = NULL, transfer_id = NULL, shifted = NULL,
           flow = CASE flow WHEN 'opening' THEN 'opening' ELSE 'normal' END WHERE id = ?""",
        (tx_id,),
    )


@router.post("/transactions/{tx_id}/always")
def always(tx_id: int, conn: Conn, user: User):
    """Turns the user's decision into a rule for everyone with this name."""
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        if t["category_id"] is None or not t["payee"]:
            raise HTTPException(400, "Wähle zuerst eine Kategorie.")
        rule = {
            "stage": None,
            "conditions_op": "and",
            "conditions": [{"field": "payee", "op": "is", "value": t["payee"]}],
            "actions": [{"op": "set", "field": "category", "value": t["category_id"]}],
        }
        _drop_same_condition(conn, t["space_id"], rule["conditions"])
        rule_id = _store_rule(conn, t["space_id"], rule)
        changed = engine.recategorize_open(conn, t["space_id"])
    return {"rule_id": rule_id, "changed": changed}


def _drop_same_condition(conn, space_id: int, conditions: list) -> None:
    """A newer decision about the same name replaces the older one."""
    for r in conn.execute("SELECT * FROM rules WHERE space_id = ?", (space_id,)).fetchall():
        if [(c.get("field"), c.get("op"), str(c.get("value")).lower()) for c in json.loads(r["conditions"])] == [
            (c["field"], c["op"], str(c["value"]).lower()) for c in conditions
        ]:
            conn.execute("DELETE FROM rules WHERE id = ?", (r["id"],))


class NewTx(BaseModel):
    account_id: int
    date: Day
    amount: Cents
    payee: Name
    notes: Text = ""
    category_id: int | None = None


@router.post("/transactions")
def add_transaction(body: NewTx, conn: Conn, user: User):
    """For cash, or for accounts without a bank connection."""
    with tx(conn):
        account = own_account(conn, user, body.account_id)
        if body.category_id is not None:
            own_category(conn, user, body.category_id, account["space_id"])
        new = conn.execute(
            """INSERT INTO transactions (account_id, date, amount, payee, raw_payee, notes, source, category_id,
               cat_source, cat_reason) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?)""",
            (
                body.account_id, str(body.date), body.amount, body.payee, body.payee, body.notes, body.category_id,
                "manual" if body.category_id else None, "Von dir eingeordnet" if body.category_id else "",
            ),
        ).lastrowid  # fmt: skip
        if not body.category_id:
            engine.categorize(conn, [new])
    return _items(conn, user, [new])[0]


@router.delete("/transactions/{tx_id}")
def delete_transaction(tx_id: int, conn: Conn, user: User):
    with tx(conn):
        own_transaction(conn, user, tx_id)
        _remove(conn, tx_id)
    return {"ok": True}


def _remove(conn, tx_id: int) -> None:
    """Only hidden, otherwise the bank would bring it again."""
    _clear(conn, tx_id)
    conn.execute("UPDATE transactions SET deleted = 1, dup_of = NULL WHERE id = ?", (tx_id,))


# --- categories ----------------------------------------------------------------------------


@router.get("/categories")
def categories(conn: Conn, user: User):
    mine = space_ids(conn, user)
    return [
        dict(r)
        for r in conn.execute(
            f"""SELECT c.id, c.space_id, shown_name(c.key, c.name) AS name, c.kind, c.hidden, c.month_limit,
                  (SELECT count(*) FROM transactions t WHERE t.category_id = c.id AND t.deleted = 0)
                  + (SELECT count(*) FROM splits s WHERE s.category_id = c.id)
                  + (SELECT count(*) FROM shares s WHERE s.category_id = c.id) AS used
                FROM categories c WHERE c.space_id IN ({placeholders(mine)})
                ORDER BY c.space_id, c.kind = 'income', c.kind = 'saving', name COLLATE NOCASE""",
            mine,
        )
    ]


class CategoryBody(BaseModel):
    name: Name
    kind: Literal["expense", "income", "saving"]
    hidden: bool = False


class NewCategory(CategoryBody):
    space_id: int


@router.post("/categories")
def add_category(body: NewCategory, conn: Conn, user: User):
    own_space(conn, user, body.space_id)
    return {
        "id": _unique(
            conn,
            "INSERT INTO categories (space_id, name, kind, sort) VALUES (?, ?, ?, 100)",
            (body.space_id, body.name, body.kind),
        ).lastrowid
    }


@router.put("/categories/{category_id}")
def change_category(category_id: int, body: CategoryBody, conn: Conn, user: User):
    old = own_category(conn, user, category_id)
    # Saved without a new name, a default category goes on following the language.
    name = old["name"] if body.name == defaults.shown_name(old["key"], old["name"]) else body.name
    _unique(
        conn,
        "UPDATE categories SET name = ?, kind = ?, hidden = ? WHERE id = ?",
        (name, body.kind, int(body.hidden), category_id),
    )
    return {"ok": True}


class Limit(BaseModel):
    space_id: int
    category_id: int | None = None  # None = everything spent in this space
    amount: Annotated[int, Field(gt=0, le=10**12)] | None = None  # None = no limit


@router.put("/limits")
def set_limit(body: Limit, conn: Conn, user: User):
    own_space(conn, user, body.space_id)
    if body.category_id is None:
        conn.execute("UPDATE spaces SET month_limit = ? WHERE id = ?", (body.amount, body.space_id))
        return {"ok": True}
    if own_category(conn, user, body.category_id, body.space_id)["kind"] != "expense":
        raise HTTPException(400, "Limits gibt es nur für Ausgaben.")
    conn.execute("UPDATE categories SET month_limit = ? WHERE id = ?", (body.amount, body.category_id))
    return {"ok": True}


def _unique(conn, sql: str, args: tuple):
    try:
        return conn.execute(sql, args)
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Eine Kategorie mit diesem Namen gibt es schon.") from None


@router.delete("/categories/{category_id}")
def delete_category(category_id: int, conn: Conn, user: User, move_to: int | None = None):
    """Bookings and rules move to another category; without one, the bookings are open again."""
    with tx(conn):
        old = own_category(conn, user, category_id)
        if move_to is not None:
            if move_to == category_id:
                raise HTTPException(400, "Wähle eine andere Kategorie.")
            own_category(conn, user, move_to, old["space_id"])
            conn.execute("UPDATE transactions SET category_id = ? WHERE category_id = ?", (move_to, category_id))
            conn.execute("UPDATE splits SET category_id = ? WHERE category_id = ?", (move_to, category_id))
            conn.execute("UPDATE shares SET category_id = ? WHERE category_id = ?", (move_to, category_id))
        else:
            parts = "SELECT transaction_id FROM splits WHERE category_id = ?"
            conn.execute(
                f"""UPDATE transactions SET category_id = NULL, cat_source = NULL, cat_reason = '', rule_id = NULL
                    WHERE category_id = ? OR id IN ({parts})""",
                (category_id, category_id),
            )
            conn.execute(f"DELETE FROM splits WHERE transaction_id IN ({parts})", (category_id,))
        for r in conn.execute("SELECT * FROM rules WHERE space_id = ?", (old["space_id"],)).fetchall():
            actions = json.loads(r["actions"])
            if not any(a.get("field") == "category" and a["value"] == category_id for a in actions):
                continue
            if move_to is None:
                conn.execute("DELETE FROM rules WHERE id = ?", (r["id"],))
                continue
            for a in actions:
                if a.get("field") == "category" and a["value"] == category_id:
                    a["value"] = move_to
            conn.execute("UPDATE rules SET actions = ? WHERE id = ?", (json.dumps(actions), r["id"]))
        conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    return {"ok": True}


# --- rules ---------------------------------------------------------------------------------


@router.get("/rules")
def list_rules(conn: Conn, user: User):
    result = []
    for space_id in space_ids(conn, user):
        shown = engine.names(conn, space_id)
        used = dict(
            conn.execute(
                "SELECT rule_id, count(*) FROM transactions WHERE rule_id IS NOT NULL AND deleted = 0 GROUP BY 1"
            ).fetchall()
        )
        rows = {r["id"]: r for r in conn.execute("SELECT * FROM rules WHERE space_id = ?", (space_id,)).fetchall()}
        for rule in reversed(rules.rank([engine.rule_dict(r) for r in rows.values()])):
            row = rows[rule["id"]]
            result.append(
                rule
                | {
                    "space_id": space_id,
                    "enabled": bool(row["enabled"]),
                    "imported": row["import_id"] is not None,
                    "text": rules.describe(rule, shown),
                    "result": rules.effect(rule, shown),
                    "used": used.get(rule["id"], 0),
                }
            )
    return result


class RuleBody(BaseModel):
    conditions_op: Literal["and", "or"] = "and"
    stage: Literal["pre", "post"] | None = None
    conditions: Annotated[list[dict], Field(min_length=1, max_length=20)]
    actions: Annotated[list[dict], Field(min_length=1, max_length=20)]


class NewRule(RuleBody):
    space_id: int


def _store_rule(conn, space_id: int, rule: dict, rule_id: int | None = None) -> int:
    rules.check(rule)
    known = engine.names(conn, space_id)
    for part in rule["conditions"] + rule["actions"]:
        if part.get("field") in ("category", "account"):
            values = part["value"] if isinstance(part["value"], list) else [part["value"]]
            if any((part["field"], v) not in known for v in values):
                raise HTTPException(400, "Die Regel verweist auf etwas, das es in diesem Bereich nicht gibt.")
    values = (rule["stage"], rule["conditions_op"], json.dumps(rule["conditions"]), json.dumps(rule["actions"]))
    if rule_id:
        conn.execute(
            "UPDATE rules SET stage = ?, conditions_op = ?, conditions = ?, actions = ? WHERE id = ?",
            (*values, rule_id),
        )
        return rule_id
    return conn.execute(
        "INSERT INTO rules (stage, conditions_op, conditions, actions, space_id) VALUES (?, ?, ?, ?, ?)",
        (*values, space_id),
    ).lastrowid


@router.post("/rules")
def add_rule(body: NewRule, conn: Conn, user: User):
    own_space(conn, user, body.space_id)
    with tx(conn):
        rule_id = _store_rule(conn, body.space_id, body.model_dump(exclude={"space_id"}))
        return {"id": rule_id, "changed": engine.recategorize_open(conn, body.space_id)}


@router.put("/rules/{rule_id}")
def change_rule(rule_id: int, body: RuleBody, conn: Conn, user: User):
    with tx(conn):
        space_id = own_rule(conn, user, rule_id)["space_id"]
        _store_rule(conn, space_id, body.model_dump(), rule_id)
        return {"id": rule_id, "changed": engine.recategorize_open(conn, space_id, rule_id)}


class RuleSwitch(BaseModel):
    enabled: bool


@router.patch("/rules/{rule_id}")
def switch_rule(rule_id: int, body: RuleSwitch, conn: Conn, user: User):
    with tx(conn):
        space_id = own_rule(conn, user, rule_id)["space_id"]
        conn.execute("UPDATE rules SET enabled = ? WHERE id = ?", (int(body.enabled), rule_id))
        return {"changed": engine.recategorize_open(conn, space_id, rule_id)}


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, conn: Conn, user: User):
    with tx(conn):
        space_id = own_rule(conn, user, rule_id)["space_id"]
        conn.execute("UPDATE rules SET enabled = 0 WHERE id = ?", (rule_id,))
        changed = engine.recategorize_open(conn, space_id, rule_id)
        conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
        return {"changed": changed}


# --- accounts ------------------------------------------------------------------------------


@router.get("/accounts")
def accounts(conn: Conn, user: User):
    mine = space_ids(conn, user)
    marks = placeholders(mine)
    holdings: dict[int, list] = {}
    for h in conn.execute(
        f"""SELECT h.* FROM holdings h JOIN accounts a ON a.id = h.account_id
            WHERE a.space_id IN ({marks}) ORDER BY h.value DESC""",
        mine,
    ):
        holdings.setdefault(h["account_id"], []).append(
            {k: h[k] for k in ("isin", "name", "quantity", "value", "cost", "as_of")}
        )
    rows = conn.execute(
        f"""SELECT a.*, s.name AS space, c.id AS connection_id, c.last_sync, c.user_id AS owner, u.username AS owner_name,
              b.account_id IS NULL AND EXISTS (SELECT 1 FROM trades t WHERE t.account_id = a.id) AS from_file,
              (SELECT coalesce(sum(amount), 0) FROM transactions t WHERE t.account_id = a.id AND t.deleted = 0) AS booked,
              (SELECT max(date) FROM transactions t WHERE t.account_id = a.id AND t.deleted = 0
                 AND t.flow != 'opening') AS newest
            FROM accounts a JOIN spaces s ON s.id = a.space_id
            LEFT JOIN bank_accounts b ON b.account_id = a.id
            LEFT JOIN connections c ON c.id = b.connection_id LEFT JOIN users u ON u.id = c.user_id
            WHERE a.space_id IN ({marks}) ORDER BY a.closed, a.kind = 'depot', s.shared, a.id""",
        mine,
    ).fetchall()
    return [
        {k: r[k] for k in ("id", "name", "kind", "iban", "space_id", "space", "last_sync", "newest")}
        | {
            "balance": r["booked"] if r["balance"] is None else r["balance"],
            "balance_at": r["balance_at"],
            "in_stats": bool(r["in_stats"]),
            "closed": bool(r["closed"]),
            # Someone else's bank connection may feed a shared account.
            "connection_id": r["connection_id"] if r["owner"] == user["id"] else None,
            "connected": r["connection_id"] is not None,
            "fetched_by": r["owner_name"] if r["owner"] not in (None, user["id"]) else None,
            "holdings": holdings.get(r["id"], []),
            "from_file": bool(r["from_file"]),
        }
        for r in rows
    ]


class AccountBody(BaseModel):
    name: Name
    kind: Kind
    space_id: int
    # Who sees it besides me, instead of space_id. If that needs a new space, it gets this name.
    people: Annotated[list[int], Field(max_length=100)] | None = None
    space_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    in_stats: bool = True
    closed: bool = False


class NewAccount(AccountBody):
    balance: Cents = 0


def _home(conn, user, body: AccountBody) -> int:
    if body.people is None:
        return own_space(conn, user, body.space_id)
    return spaces.of_people(conn, set(known_users(conn, {*body.people, user["id"]})), body.space_name)


@router.post("/accounts")
def add_account(body: NewAccount, conn: Conn, user: User):
    with tx(conn):
        home = _home(conn, user, body)
        new = conn.execute(
            "INSERT INTO accounts (space_id, name, kind, in_stats) VALUES (?, ?, ?, ?)",
            (home, body.name, body.kind, int(body.in_stats)),
        ).lastrowid
        if body.kind == "depot":
            set_balance(conn, new, body.balance, str(date.today()))
        elif body.balance:
            conn.execute(
                """INSERT INTO transactions (account_id, date, amount, payee, source, flow)
                   VALUES (?, ?, ?, 'Anfangsbestand', 'manual', 'opening')""",
                (new, str(date.today()), body.balance),
            )
    return {"id": new, "space_id": home}


@router.put("/accounts/{account_id}")
def change_account(account_id: int, body: AccountBody, conn: Conn, user: User):
    with tx(conn):
        old = own_account(conn, user, account_id)
        home = _home(conn, user, body)
        if home != old["space_id"]:
            for owner, name in spaces.fetched_by(conn, old["space_id"], account_id).items():
                if owner != user["id"]:  # it would be taken away from the person who brings it
                    raise HTTPException(
                        400,
                        f"{name} ruft dieses Konto bei der Bank ab und kann als einzige Person ändern, wer es sieht.",
                    )
            conn.execute(
                "DELETE FROM shares WHERE space_id = ? AND transaction_id IN (SELECT id FROM transactions WHERE account_id = ?)",
                (home, account_id),
            )
            _move_categories(conn, account_id, home)
        conn.execute(
            "UPDATE accounts SET name = ?, kind = ?, space_id = ?, in_stats = ?, closed = ? WHERE id = ?",
            (body.name, body.kind, home, int(body.in_stats), int(body.closed), account_id),
        )
    return {"space_id": home}


def _move_categories(conn, account_id: int, space_id: int) -> None:
    """The account's bookings keep their category names in the new space."""
    here = "(SELECT id FROM transactions WHERE account_id = ?)"
    used = conn.execute(
        f"""SELECT * FROM categories WHERE id IN (SELECT category_id FROM transactions WHERE account_id = ?)
            OR id IN (SELECT category_id FROM splits WHERE transaction_id IN {here})""",
        (account_id, account_id),
    ).fetchall()
    moved = {}
    for c in used:
        same = conn.execute(
            """SELECT id FROM categories WHERE space_id = ? AND kind = ? AND (name = ? COLLATE NOCASE OR key = ?)
               ORDER BY name = ? COLLATE NOCASE DESC""",
            (space_id, c["kind"], c["name"], c["key"], c["name"]),
        ).fetchone()
        new = (
            same["id"]
            if same
            else conn.execute(
                "INSERT INTO categories (space_id, name, kind, sort) VALUES (?, ?, ?, 100)",
                (space_id, c["name"], c["kind"]),
            ).lastrowid
        )
        moved[c["id"]] = new
        conn.execute(
            "UPDATE transactions SET category_id = ? WHERE account_id = ? AND category_id = ?",
            (new, account_id, c["id"]),
        )
        conn.execute(
            f"UPDATE splits SET category_id = ? WHERE category_id = ? AND transaction_id IN {here}",
            (new, c["id"], account_id),
        )
    _copy_rules(conn, account_id, space_id, moved)
    conn.execute("UPDATE transactions SET rule_id = NULL, suggestions = '[]' WHERE account_id = ?", (account_id,))


def _copy_rules(conn, account_id: int, space_id: int, moved: dict[int, int]) -> None:
    """What sorted these bookings so far goes on doing so in the new space.

    Only rules about a single thing: a list of names could tell the others about private bookings.
    """
    known = {r["conditions"] for r in conn.execute("SELECT conditions FROM rules WHERE space_id = ?", (space_id,))}
    for r in conn.execute(
        "SELECT * FROM rules WHERE enabled = 1 AND id IN (SELECT rule_id FROM transactions WHERE account_id = ?)",
        (account_id,),
    ).fetchall():
        conditions, actions = json.loads(r["conditions"]), json.loads(r["actions"])
        if len(conditions) != 1 or any(isinstance(c.get("value"), list) for c in conditions):
            continue
        parts = [p for p in conditions + actions if p.get("field") in ("category", "account")]
        if any(p["field"] == "account" or p["value"] not in moved for p in parts):
            continue
        for p in parts:
            p["value"] = moved[p["value"]]
        if json.dumps(conditions) not in known:
            conn.execute(
                "INSERT INTO rules (space_id, stage, conditions_op, conditions, actions) VALUES (?, ?, ?, ?, ?)",
                (space_id, r["stage"], r["conditions_op"], json.dumps(conditions), json.dumps(actions)),
            )


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, conn: Conn, user: User):
    with tx(conn):
        own_account(conn, user, account_id)
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    return {"ok": True}
