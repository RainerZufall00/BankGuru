"""Overview, transactions, categories, rules and accounts."""

import json
import re
import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from .. import stats
from ..categorize import engine, rules
from ..db import placeholders, tx
from .deps import (
    Conn,
    User,
    chosen_spaces,
    own_account,
    own_category,
    own_rule,
    own_space,
    own_transaction,
    space_ids,
)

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
    review, count = _review(conn, spaces)
    return stats.overview(conn, spaces, month) | {
        "first_month": first,
        "last_month": last,
        "review": review,
        "review_count": count,
    }


@router.get("/overview/group")
def overview_group(
    conn: Conn,
    user: User,
    month: Month,
    side: Literal["income", "expense", "saving"],
    name: str,
    space: str = "all",
):
    found = stats.group_lines(conn, chosen_spaces(conn, user, space), month, side, name)
    items = {t["id"]: t for t in _items(conn, list({x.tx_id for x in found}))}
    # A split booking shows up with the part that belongs here.
    return [items[x.tx_id] | {"shown_amount": x.amount} for x in found]


def _review(conn, spaces: list[int], limit: int = 5) -> tuple[list[dict], int]:
    if not spaces:
        return [], 0
    where = f"""FROM transactions t JOIN accounts a ON a.id = t.account_id
        WHERE a.space_id IN ({placeholders(spaces)}) AND {engine.needs_review_sql()}"""
    count = conn.execute(f"SELECT count(*) {where}", spaces).fetchone()[0]
    ids = [
        r[0] for r in conn.execute(f"SELECT t.id {where} ORDER BY t.date DESC, t.id DESC LIMIT {limit}", spaces)
    ]
    return _items(conn, ids), count


# --- transactions --------------------------------------------------------------------------


def _items(conn, ids: list[int]) -> list[dict]:
    """Transactions as the interface needs them, in the order of ids."""
    if not ids:
        return []
    marks = placeholders(ids)
    rows = conn.execute(
        f"""SELECT t.*, a.name AS account, a.space_id, c.name AS category, ta.name AS transfer_account,
               d.date AS dup_date, d.payee AS dup_payee, d.purpose AS dup_purpose, {engine.needs_review_sql()} AS open
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN accounts ta ON ta.id = t.transfer_account_id
            LEFT JOIN transactions d ON d.id = t.dup_of
            WHERE t.id IN ({marks})""",
        ids,
    ).fetchall()
    splits: dict[int, list] = {}
    for s in conn.execute(
        f"""SELECT s.*, c.name AS category FROM splits s LEFT JOIN categories c ON c.id = s.category_id
            WHERE s.transaction_id IN ({marks}) ORDER BY s.id""",
        ids,
    ):
        splits.setdefault(s["transaction_id"], []).append(
            {"category_id": s["category_id"], "category": s["category"], "amount": s["amount"], "note": s["note"]}
        )
    popular = {s: _popular(conn, s) for s in {r["space_id"] for r in rows if r["open"]}}
    shown = (
        "id", "date", "amount", "payee", "raw_payee", "purpose", "notes", "counter_iban", "booking_text",
        "source", "account_id", "account", "space_id", "category_id", "category", "cat_source", "cat_reason",
        "flow", "transfer_account",
    )  # fmt: skip
    result = {}
    for r in rows:
        item = {k: r[k] for k in shown} | {"open": bool(r["open"]), "splits": splits.get(r["id"], [])}
        item["suggestions"] = []
        if r["open"]:
            names = popular[r["space_id"]]
            wanted = [c for c in json.loads(r["suggestions"]) if c in names["all"]]
            wanted += [c for c in names["income" if r["amount"] > 0 else "expense"] if c not in wanted]
            item["suggestions"] = [{"id": c, "name": names["all"][c]} for c in wanted[:3]]
        if r["dup_of"]:
            item["duplicate"] = {"date": r["dup_date"], "payee": r["dup_payee"], "purpose": r["dup_purpose"]}
        result[r["id"]] = item
    return [result[i] for i in ids if i in result]


def _popular(conn, space_id: int) -> dict:
    """Categories by how often they are used, to fill up the suggestions."""
    rows = conn.execute(
        """SELECT c.id, c.name, c.kind, count(t.id) AS n FROM categories c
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
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
):
    spaces = chosen_spaces(conn, user, space)
    if not spaces:
        return {"items": [], "total": 0, "sum": 0, "open": 0}
    base = f"a.space_id IN ({placeholders(spaces)}) AND t.deleted = 0"
    where, args = [base], [*spaces]
    if show == "open":
        where.append(engine.needs_review_sql())
    elif show == "income":
        where.append("t.amount > 0 AND t.flow = 'normal'")
    if account:
        where.append("t.account_id = ?")
        args.append(account)
    if category:
        where.append(
            "(t.category_id = ? OR EXISTS (SELECT 1 FROM splits s WHERE s.transaction_id = t.id AND s.category_id = ?))"
        )
        args += [category, category]
    if month:
        where.append("substr(t.date, 1, 7) = ?")
        args.append(month)
    for word in q.split():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        fields = ["t.payee", "t.raw_payee", "t.purpose", "t.notes", "c.name"]
        parts = [f"{f} LIKE ? ESCAPE '\\'" for f in fields]
        args += [like] * len(fields)
        if re.fullmatch(r"-?[\d.]+(,\d{1,2})?", word):  # "54,23" finds the amount
            parts.append("abs(t.amount) = ?" if "," in word else "abs(t.amount) / 100 = ?")
            digits = word.lstrip("-").replace(".", "")
            euros, _, cents = digits.partition(",")
            args.append(int(euros or 0) * 100 + int(cents.ljust(2, "0")) if cents else int(euros or 0))
        where.append(f"({' OR '.join(parts)})")
    source = f"""FROM transactions t JOIN accounts a ON a.id = t.account_id
        LEFT JOIN categories c ON c.id = t.category_id WHERE {" AND ".join(where)}"""
    total, amount = conn.execute(f"SELECT count(*), coalesce(sum(t.amount), 0) {source}", args).fetchone()
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT t.id {source} ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?", [*args, limit, offset]
        )
    ]
    _, still_open = _review(conn, spaces, limit=0)
    return {"items": _items(conn, ids), "total": total, "sum": amount, "open": still_open}


@router.get("/transactions/{tx_id}")
def transaction(tx_id: int, conn: Conn, user: User):
    own_transaction(conn, user, tx_id)
    return _items(conn, [tx_id])[0]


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


@router.patch("/transactions/{tx_id}")
def change_transaction(tx_id: int, body: TxChange, conn: Conn, user: User):
    sent = body.model_fields_set
    with tx(conn):
        t = own_transaction(conn, user, tx_id)
        if "duplicate" in sent:
            conn.execute(
                "UPDATE transactions SET dup_of = NULL, deleted = ? WHERE id = ?",
                (int(bool(body.duplicate)), tx_id),
            )
            if body.duplicate:
                return {"deleted": True}
        if body.payee is not None:
            conn.execute("UPDATE transactions SET payee = ? WHERE id = ?", (body.payee, tx_id))
        if body.notes is not None:
            conn.execute("UPDATE transactions SET notes = ? WHERE id = ?", (body.notes, tx_id))
        if body.transfer:
            if body.transfer_account_id:
                own_account(conn, user, body.transfer_account_id)
                if body.transfer_account_id == t["account_id"]:
                    raise HTTPException(400, "Eine Umbuchung braucht zwei verschiedene Konten.")
            _clear(conn, tx_id)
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
    return _items(conn, [tx_id])[0]


def _clear(conn, tx_id: int) -> None:
    """Back to undecided; a linked counterpart loses its link, too."""
    conn.execute("DELETE FROM splits WHERE transaction_id = ?", (tx_id,))
    conn.execute("UPDATE transactions SET transfer_id = NULL WHERE transfer_id = ?", (tx_id,))
    conn.execute(
        """UPDATE transactions SET category_id = NULL, cat_source = NULL, cat_reason = '', rule_id = NULL,
           transfer_account_id = NULL, transfer_id = NULL,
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
    date: date
    amount: Cents
    payee: Name
    notes: Text = ""
    category_id: int | None = None


@router.post("/transactions")
def add_transaction(body: NewTx, conn: Conn, user: User):
    """For cash, or for accounts without a bank connection."""
    with tx(conn):
        account = own_account(conn, user, body.account_id)
        if body.category_id:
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
    return _items(conn, [new])[0]


@router.delete("/transactions/{tx_id}")
def delete_transaction(tx_id: int, conn: Conn, user: User):
    with tx(conn):
        own_transaction(conn, user, tx_id)
        _clear(conn, tx_id)
        conn.execute("UPDATE transactions SET deleted = 1, dup_of = NULL WHERE id = ?", (tx_id,))
    return {"ok": True}


# --- categories ----------------------------------------------------------------------------


@router.get("/categories")
def categories(conn: Conn, user: User):
    mine = space_ids(conn, user)
    return [
        dict(r)
        for r in conn.execute(
            f"""SELECT c.id, c.space_id, c.name, c.kind, c.hidden,
                  (SELECT count(*) FROM transactions t WHERE t.category_id = c.id AND t.deleted = 0)
                  + (SELECT count(*) FROM splits s WHERE s.category_id = c.id) AS used
                FROM categories c WHERE c.space_id IN ({placeholders(mine)})
                ORDER BY c.space_id, c.kind = 'income', c.kind = 'saving', c.name COLLATE NOCASE""",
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
    own_category(conn, user, category_id)
    _unique(
        conn,
        "UPDATE categories SET name = ?, kind = ?, hidden = ? WHERE id = ?",
        (body.name, body.kind, int(body.hidden), category_id),
    )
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
        else:
            conn.execute(
                """UPDATE transactions SET category_id = NULL, cat_source = NULL, cat_reason = '', rule_id = NULL
                   WHERE category_id = ?""",
                (category_id,),
            )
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
        return {"id": rule_id, "changed": engine.recategorize_open(conn, space_id)}


class RuleSwitch(BaseModel):
    enabled: bool


@router.patch("/rules/{rule_id}")
def switch_rule(rule_id: int, body: RuleSwitch, conn: Conn, user: User):
    with tx(conn):
        space_id = own_rule(conn, user, rule_id)["space_id"]
        conn.execute("UPDATE rules SET enabled = ? WHERE id = ?", (int(body.enabled), rule_id))
        return {"changed": engine.recategorize_open(conn, space_id)}


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, conn: Conn, user: User):
    with tx(conn):
        space_id = own_rule(conn, user, rule_id)["space_id"]
        conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
        return {"changed": engine.recategorize_open(conn, space_id)}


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
        holdings.setdefault(h["account_id"], []).append({k: h[k] for k in ("isin", "name", "quantity", "value")})
    rows = conn.execute(
        f"""SELECT a.*, s.name AS space, c.id AS connection_id, c.last_sync, c.user_id AS owner,
              (SELECT coalesce(sum(amount), 0) FROM transactions t WHERE t.account_id = a.id AND t.deleted = 0) AS booked,
              (SELECT max(date) FROM transactions t WHERE t.account_id = a.id AND t.deleted = 0
                 AND t.flow != 'opening') AS newest
            FROM accounts a JOIN spaces s ON s.id = a.space_id
            LEFT JOIN bank_accounts b ON b.account_id = a.id
            LEFT JOIN connections c ON c.id = b.connection_id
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
            "holdings": holdings.get(r["id"], []),
        }
        for r in rows
    ]


class AccountBody(BaseModel):
    name: Name
    kind: Kind
    space_id: int
    in_stats: bool = True
    closed: bool = False


class NewAccount(AccountBody):
    balance: Cents = 0


@router.post("/accounts")
def add_account(body: NewAccount, conn: Conn, user: User):
    own_space(conn, user, body.space_id)
    with tx(conn):
        new = conn.execute(
            "INSERT INTO accounts (space_id, name, kind, in_stats) VALUES (?, ?, ?, ?)",
            (body.space_id, body.name, body.kind, int(body.in_stats)),
        ).lastrowid
        if body.balance:
            conn.execute(
                """INSERT INTO transactions (account_id, date, amount, payee, source, flow)
                   VALUES (?, ?, ?, 'Anfangsbestand', 'manual', 'opening')""",
                (new, str(date.today()), body.balance),
            )
    return {"id": new}


@router.put("/accounts/{account_id}")
def change_account(account_id: int, body: AccountBody, conn: Conn, user: User):
    with tx(conn):
        old = own_account(conn, user, account_id)
        own_space(conn, user, body.space_id)
        if body.space_id != old["space_id"]:
            _move_categories(conn, account_id, body.space_id)
        conn.execute(
            "UPDATE accounts SET name = ?, kind = ?, space_id = ?, in_stats = ?, closed = ? WHERE id = ?",
            (body.name, body.kind, body.space_id, int(body.in_stats), int(body.closed), account_id),
        )
    return {"ok": True}


def _move_categories(conn, account_id: int, space_id: int) -> None:
    """The account's bookings keep their category names in the new space."""
    here = "(SELECT id FROM transactions WHERE account_id = ?)"
    used = conn.execute(
        f"""SELECT * FROM categories WHERE id IN (SELECT category_id FROM transactions WHERE account_id = ?)
            OR id IN (SELECT category_id FROM splits WHERE transaction_id IN {here})""",
        (account_id, account_id),
    ).fetchall()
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
        conn.execute(
            "UPDATE transactions SET category_id = ? WHERE account_id = ? AND category_id = ?",
            (new, account_id, c["id"]),
        )
        conn.execute(
            f"UPDATE splits SET category_id = ? WHERE category_id = ? AND transaction_id IN {here}",
            (new, c["id"], account_id),
        )
    conn.execute("UPDATE transactions SET rule_id = NULL, suggestions = '[]' WHERE account_id = ?", (account_id,))


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, conn: Conn, user: User):
    with tx(conn):
        own_account(conn, user, account_id)
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    return {"ok": True}
