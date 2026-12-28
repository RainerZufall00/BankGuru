"""Import from Actual Budget: accounts, categories, payees, transactions and rules.

Works on the ZIP from "Einstellungen → Daten exportieren", which holds db.sqlite. Actual replaces
ids through mapping tables when payees or categories are merged; those are followed here.
"""

import io
import json
import sqlite3
import tempfile
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from ..categorize import defaults, rules
from ..categorize.text import strip_masked_iban
from ..db import tx
from ..ingest import Booking, same_from_other_source

MAX_DB_BYTES = 500 * 1024 * 1024
# The database stores rule fields under internal names.
_FIELDS = {"description": "payee", "imported_description": "imported_payee", "acct": "account"}


class ActualError(ValueError):
    pass


@contextmanager
def open_export(data: bytes):
    """Yields a read-only connection to the database inside the export."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entry = next((i for i in z.infolist() if i.filename.rsplit("/", 1)[-1] == "db.sqlite"), None)
            if entry is None:
                raise ActualError("In der ZIP-Datei fehlt db.sqlite. Ist das ein Export aus Actual?")
            if entry.file_size > MAX_DB_BYTES:
                raise ActualError("Der Export ist zu groß.")
            content = z.read(entry)
    except (zipfile.BadZipFile, RuntimeError):
        raise ActualError("Das ist keine lesbare ZIP-Datei.") from None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "db.sqlite"
        path.write_bytes(content)
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA trusted_schema = OFF")
        try:
            conn.execute("SELECT id FROM accounts LIMIT 1")
            conn.execute("SELECT id FROM transactions LIMIT 1")
            yield conn
        except sqlite3.DatabaseError as e:
            raise ActualError(f"Die Datenbank im Export ist nicht lesbar ({e}).") from None
        finally:
            conn.close()


def _rows(conn, table: str) -> list[dict]:
    """All living rows. Older exports lack some tables and columns, so callers use .get()."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
        return []
    return [dict(r) for r in conn.execute(f'SELECT * FROM "{table}"')]


def _day(number: int) -> str:
    return f"{number // 10000:04}-{number // 100 % 100:02}-{number % 100:02}"


class Export:
    """The export in BankGuru's terms, still with Actual's ids."""

    def __init__(self, conn):
        def alive(rows):
            return [r for r in rows if not r.get("tombstone")]

        self.accounts = alive(_rows(conn, "accounts"))
        self.groups = {g["id"]: g["name"] for g in _rows(conn, "category_groups")}
        self.categories = {c["id"]: c for c in alive(_rows(conn, "categories"))}
        self.cat_map = {r["id"]: r["transferId"] for r in _rows(conn, "category_mapping")}
        self.payee_map = {r["id"]: r["targetId"] for r in _rows(conn, "payee_mapping")}
        account_names = {a["id"]: a["name"] for a in self.accounts}
        self.payees, self.transfer_payees = {}, set()
        for p in _rows(conn, "payees"):
            if p.get("transfer_acct"):
                self.payees[p["id"]] = account_names.get(p["transfer_acct"], "")
                self.transfer_payees.add(p["id"])
            else:
                self.payees[p["id"]] = strip_masked_iban(p["name"] or "")
        self.schedules = {
            s["rule"]: s.get("name") or "" for s in alive(_rows(conn, "schedules")) if not s.get("completed")
        }
        self.rules = alive(_rows(conn, "rules"))
        known = set(account_names)
        found = [
            t
            for t in alive(_rows(conn, "transactions"))
            if t.get("acct") in known and t.get("date") and t.get("amount") is not None
        ]
        self.children = defaultdict(list)
        for t in found:
            if t.get("isChild"):
                self.children[t.get("parent_id") or t["id"].split("/")[0]].append(t)
        self.transactions = [t for t in found if not t.get("isChild")]
        for parts in self.children.values():
            parts.sort(key=lambda t: -(t.get("sort_order") or 0))

    def category(self, cid) -> str | None:
        cid = self.cat_map.get(cid, cid)
        return cid if cid in self.categories else None

    def payee(self, pid) -> str:
        return self.payees.get(self.payee_map.get(pid, pid)) or ""

    def is_opening(self, t: dict) -> bool:
        return bool(t.get("starting_balance_flag"))


def _convert_rule(export: Export, row: dict) -> dict:
    """The rule in BankGuru's form, still with Actual's ids for accounts and categories."""
    try:
        conditions, actions = json.loads(row["conditions"] or "[]"), json.loads(row["actions"] or "[]")
    except ValueError:
        raise rules.RuleError("Die Regel ist beschädigt.") from None

    def cond(c: dict) -> dict:
        field, op, value = _FIELDS.get(c["field"], c["field"]), c["op"], c.get("value")
        if op in ("onBudget", "offBudget"):
            raise rules.RuleError("Budget-Konten unterscheidet BankGuru nicht.")
        many = value if isinstance(value, list) else [value]
        if field == "payee":
            if any(export.payee_map.get(v, v) in export.transfer_payees for v in many):
                raise rules.RuleError("Umbuchungen erkennt BankGuru selbst, dafür braucht es keine Regel.")
            many = [export.payee(v) if v else "" for v in many]
            if any(v and not name for v, name in zip(value if isinstance(value, list) else [value], many)):
                raise rules.RuleError("Den Empfänger dieser Regel gibt es in Actual nicht mehr.")
        elif field == "imported_payee" and op in ("is", "isNot", "oneOf", "notOneOf", "contains"):
            many = [strip_masked_iban(v) if isinstance(v, str) else v for v in many]
        elif field == "category":
            many = [export.category(v) for v in many]
        done = {"field": field, "op": op, "value": many if isinstance(value, list) else many[0]}
        return done | ({"options": c["options"]} if c.get("options") else {})

    def action(a: dict) -> dict | None:
        field, value, options = _FIELDS.get(a.get("field"), a.get("field")), a.get("value"), a.get("options")
        if a["op"] == "link-schedule":
            return None
        if a["op"] == "set" and not (options or {}).get("formula") and not (options or {}).get("template"):
            if field == "payee_name":
                field = "payee"
            elif field == "payee":
                if export.payee_map.get(value, value) in export.transfer_payees:
                    raise rules.RuleError("Umbuchungen erkennt BankGuru selbst, dafür braucht es keine Regel.")
                value = export.payee(value) or None
            elif field == "category":
                value = export.category(value)
                if value is None:
                    raise rules.RuleError("Die Kategorie dieser Regel gibt es in Actual nicht mehr.")
            elif field == "cleared":
                return None
        return {"op": a["op"], "field": field, "value": value} | ({"options": options} if options else {})

    done = {
        "id": row["id"],
        "stage": row.get("stage") if row.get("stage") in ("pre", "post") else None,
        "conditions_op": row.get("conditions_op") or "and",
        "conditions": [cond(c) for c in conditions],
        "actions": [a for a in map(action, actions) if a],
    }
    rules.check(done)
    return done


def _guess_kind(account: dict) -> str:
    name = (account["name"] + " " + (account.get("type") or "")).lower()
    for kind, hints in {
        "depot": ("depot", "trade republic", "zero", "invest", "scalable", "flatex", "aktien", "etf", "krypto"),
        "savings": ("tagesgeld", "festgeld", "spar", "saving"),
        "card": ("kreditkarte", "visa", "mastercard", "credit", "amex"),
        "cash": ("bargeld", "bar ", "cash", "geldbeutel", "portemonnaie"),
    }.items():
        if any(h in name for h in hints):
            return kind
    return "giro"


def preview(data: bytes) -> dict:
    with open_export(data) as conn:
        export = Export(conn)
    names = {("category", c): v["name"] for c, v in export.categories.items()}
    names |= {("account", a["id"]): a["name"] for a in export.accounts}
    usable, refused = [], []
    for row in sorted(export.rules, key=lambda r: r["id"]):
        if row["id"] in export.schedules:
            continue
        try:
            rule = _convert_rule(export, row)
            usable.append({"id": row["id"], "text": rules.describe(rule, names), "result": _effect(rule, names)})
        except (rules.RuleError, KeyError, TypeError, AttributeError) as e:
            reason = str(e) if isinstance(e, rules.RuleError) else "Die Regel hat ein unbekanntes Format."
            refused.append({"id": row["id"], "text": _rough_text(export, row, names), "reason": reason})
    days = [_day(t["date"]) for t in export.transactions if not export.is_opening(t)]
    accounts = []
    for a in export.accounts:
        own = [t for t in export.transactions if t["acct"] == a["id"]]
        own_days = [_day(t["date"]) for t in own if not export.is_opening(t)]
        accounts.append(
            {
                "id": a["id"],
                "name": a["name"],
                "kind": _guess_kind(a),
                "offbudget": bool(a.get("offbudget")),
                "closed": bool(a.get("closed")),
                "count": len(own),
                "first": min(own_days, default=None),
                "last": max(own_days, default=None),
                "balance": sum(t["amount"] for t in own),
            }
        )
    broken = sum(
        sum(c["amount"] for c in export.children[t["id"]]) != t["amount"]
        for t in export.transactions
        if t["id"] in export.children
    )
    return {
        "accounts": accounts,
        "categories": sorted(c["name"] for c in export.categories.values()),
        "transactions": len(export.transactions),
        "splits": sum(t["id"] in export.children for t in export.transactions),
        "broken_splits": broken,
        "first": min(days, default=None),
        "last": max(days, default=None),
        "rules": usable,
        "refused_rules": refused,
        "schedules": len(export.schedules),
    }


def _effect(rule: dict, names: dict) -> str:
    parts = []
    for a in rule["actions"]:
        if a["op"] == "set" and a["field"] == "category":
            parts.append(names.get(("category", a["value"]), "?"))
        elif a["op"] == "set" and a["field"] == "payee":
            parts.append(f"Empfänger „{a['value']}“")
        elif a["op"] != "set-split-amount":
            parts.append(f"Notiz „{str(a['value']).strip()}“")
    return ", ".join(parts)


def _rough_text(export: Export, row: dict, names: dict) -> str:
    """A best effort description of a rule that cannot be used."""
    try:
        parts = []
        for c in json.loads(row["conditions"] or "[]"):
            field, value = _FIELDS.get(c["field"], c["field"]), c.get("value")
            shown = [
                (export.payee(v) if field == "payee" else names.get((field, v), v))
                for v in (value if isinstance(value, list) else [value])
            ]
            parts.append(f"{field} {c['op']} {', '.join(map(str, shown))}".strip())
        return "; ".join(parts) or "ohne Bedingung"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "nicht lesbar"


def run(conn, data: bytes, import_id: int, accounts: list[dict], cutoff: str | None, rule_ids: set[str]) -> dict:
    """Imports the chosen parts.

    accounts: [{id, action: 'create' | 'link', space_id, account_id, name, kind}]; others are skipped.
    cutoff: transactions after this day are left to the bank.
    """
    with open_export(data) as source:
        export = Export(source)
    chosen = {a["id"]: a for a in accounts}
    by_id = {a["id"]: a for a in export.accounts}
    cutoff = cutoff or "9999-12-31"
    with tx(conn):
        account_ids: dict[str, int] = {}
        for aid, a in chosen.items():
            if a["action"] == "link":
                account_ids[aid] = a["account_id"]
            else:
                old = by_id[aid]
                account_ids[aid] = conn.execute(
                    """INSERT INTO accounts (space_id, name, kind, in_stats, closed, import_id)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        a["space_id"], a["name"], a["kind"],
                        int(not old.get("offbudget") and a["kind"] != "depot"),
                        int(bool(old.get("closed"))), import_id,
                    ),
                ).lastrowid  # fmt: skip
        spaces = {a["space_id"] for a in chosen.values()}
        categories = {s: _categories(conn, export, s, import_id) for s in spaces}
        new_ids: dict[str, int] = {}
        skipped = 0
        for t in sorted(export.transactions, key=lambda t: (t["date"], t.get("sort_order") or 0)):
            if t["acct"] not in chosen:
                continue
            if _day(t["date"]) > cutoff and not export.is_opening(t):
                skipped += 1
                continue
            space = categories[chosen[t["acct"]]["space_id"]]
            linked = chosen[t["acct"]]["action"] == "link"
            new_ids[t["id"]] = _transaction(conn, export, t, account_ids[t["acct"]], space, import_id, linked)
        transfers = _transfers(conn, export, new_ids, account_ids, chosen, categories)
        rules_done = _rules(conn, export, spaces, categories, chosen, account_ids, import_id, rule_ids)
        compare = []
        for aid, account_id in account_ids.items():
            own = [t for t in export.transactions if t["acct"] == aid]
            last = max((_day(t["date"]) for t in own if not export.is_opening(t)), default=None)
            if last:
                # The bank may still deliver late bookings, so its fetch overlaps by a week.
                start = date.fromisoformat(min(last, cutoff)) - timedelta(days=7)
                conn.execute("UPDATE accounts SET sync_from = ? WHERE id = ?", (str(start), account_id))
            here = conn.execute(
                """SELECT total(amount) FROM transactions t JOIN tx_keys k ON k.transaction_id = t.id
                   WHERE t.account_id = ? AND k.source = 'actual' AND k.import_id = ?""",
                (account_id, import_id),
            ).fetchone()[0]
            before = sum(t["amount"] for t in own if _day(t["date"]) <= cutoff or export.is_opening(t))
            compare.append({"name": by_id[aid]["name"], "actual": before, "bankguru": int(here)})
    return {
        "transactions": len(new_ids),
        "skipped_after_cutoff": skipped,
        "transfers": transfers,
        "rules": rules_done,
        "categories": sum(
            conn.execute("SELECT count(*) FROM categories WHERE import_id = ?", (import_id,)).fetchone()
        ),
        "balances": compare,
    }


def _categories(conn, export: Export, space_id: int, import_id: int) -> dict[str, int]:
    """Maps Actual's categories to those of the space, creating what is missing.

    A default category that means the same takes over the user's own name.
    """
    have = [dict(r) for r in conn.execute("SELECT * FROM categories WHERE space_id = ?", (space_id,))]
    result: dict[str, int] = {}
    used: set[int] = set()
    wanted = []
    for cid, c in export.categories.items():
        group = export.groups.get(c["cat_group"], "")
        kind = "income" if c.get("is_income") else "expense"
        if kind == "income" and c["name"] in ("Starting Balances", "Startguthaben"):
            continue
        if kind == "expense" and defaults.guess_key(group, "expense") == "saving":
            kind = "saving"
        wanted.append((cid, c["name"].strip(), kind))
    for cid, name, kind in wanted:  # same names first, they must not lose their place to a lookalike
        same = next(
            (h for h in have if h["name"].lower() == name.lower() and (h["kind"] == "income") == (kind == "income")),
            None,
        )
        if same:
            result[cid] = same["id"]
            used.add(same["id"])
    for cid, name, kind in wanted:
        if cid in result:
            continue
        key = defaults.guess_key(name, kind)
        like = next((h for h in have if key and h["key"] == key and h["id"] not in used), None)
        if like and like["import_id"] is None and not _in_use(conn, like["id"]):
            conn.execute("UPDATE categories SET name = ? WHERE id = ?", (name, like["id"]))
            result[cid] = like["id"]
        else:
            result[cid] = conn.execute(
                """INSERT INTO categories (space_id, name, kind, sort, import_id)
                   VALUES (?, ?, ?, 100, ?)""",
                (space_id, name, kind, import_id),
            ).lastrowid
        used.add(result[cid])
    return result


def _in_use(conn, category_id: int) -> bool:
    return bool(conn.execute("SELECT 1 FROM transactions WHERE category_id = ?", (category_id,)).fetchone())


def _transaction(conn, export, t: dict, account_id: int, categories: dict, import_id: int, linked: bool) -> int:
    payee = export.payee(t.get("description"))
    parts = export.children.get(t["id"], [])
    whole = sum(p["amount"] for p in parts) == t["amount"]
    if parts and not whole:
        parts = []  # unfinished split in Actual: keep the amount, let the user decide
    category = None if parts else categories.get(export.category(t.get("category")))
    opening = export.is_opening(t)
    decided = category or parts
    if linked and (known := _already_there(conn, t, payee, account_id, category, import_id)):
        return known
    new = conn.execute(
        """INSERT INTO transactions (account_id, date, amount, payee, raw_payee, purpose, source, import_id,
             category_id, cat_source, cat_reason, flow) VALUES (?, ?, ?, ?, ?, ?, 'actual', ?, ?, ?, ?, ?)""",
        (
            account_id, _day(t["date"]), t["amount"], payee,
            strip_masked_iban(t.get("imported_description") or "") or payee,
            t.get("notes") or "", import_id, None if opening else category,
            "import" if decided and not opening else None,
            "Aus Actual übernommen" if decided and not opening else "",
            "opening" if opening else "normal",
        ),
    ).lastrowid  # fmt: skip
    # The key only says "came from Actual"; bank bookings are matched by amount, day and text.
    conn.execute("INSERT INTO tx_keys VALUES (?, 'actual', ?, ?)", (new, t["id"], import_id))
    conn.executemany(
        "INSERT INTO splits (transaction_id, category_id, amount, note) VALUES (?, ?, ?, ?)",
        [(new, categories.get(export.category(p.get("category"))), p["amount"], p.get("notes") or "") for p in parts],
    )
    return new


def _already_there(conn, t: dict, payee: str, account_id: int, category, import_id: int) -> int | None:
    """When joining an existing account: the booking may be there from the bank or an earlier import."""
    row = conn.execute(
        """SELECT t.id FROM tx_keys k JOIN transactions t ON t.id = k.transaction_id
           WHERE k.source = 'actual' AND k.key = ? AND t.account_id = ?""",
        (t["id"], account_id),
    ).fetchone()
    if row:
        return row["id"]
    booking = Booking(_day(t["date"]), t["amount"], t.get("imported_description") or payee, t.get("notes") or "")
    row, sure = same_from_other_source(conn, account_id, "actual", booking, set())
    if row is None or not sure:
        return None
    conn.execute("INSERT INTO tx_keys VALUES (?, 'actual', ?, ?)", (row["id"], t["id"], import_id))
    if category and row["cat_source"] != "manual" and row["flow"] == "normal":
        conn.execute(
            """UPDATE transactions SET category_id = ?, cat_source = 'import', cat_reason = 'Aus Actual übernommen',
               rule_id = NULL WHERE id = ?""",
            (category, row["id"]),
        )
    return row["id"]


def _transfers(conn, export: Export, new_ids, account_ids, chosen, categories) -> int:
    count = 0
    everything = export.transactions + [c for parts in export.children.values() for c in parts]
    other_account = {t["id"]: t["acct"] for t in everything}
    for t in export.transactions:
        target = other_account.get(t.get("transferred_id"))
        if t["id"] not in new_ids or target is None:
            continue
        # A category on a transfer means: the user wants it counted as spending (money to a depot).
        counted = categories[chosen[t["acct"]]["space_id"]].get(export.category(t.get("category")))
        conn.execute(
            """UPDATE transactions SET flow = ?, transfer_account_id = ?, transfer_id = ?,
                 cat_reason = CASE WHEN ? THEN cat_reason ELSE 'Umbuchung zwischen eigenen Konten' END
               WHERE id = ?""",
            (
                "normal" if counted else "transfer", account_ids.get(target), new_ids.get(t["transferred_id"]),
                bool(counted), new_ids[t["id"]],
            ),
        )  # fmt: skip
        count += t["amount"] < 0
    return count


def _rules(conn, export, spaces, categories, chosen, account_ids, import_id, rule_ids) -> int:
    count = 0
    # Inserted in order of Actual's ids, because that is how Actual breaks ties.
    for row in sorted(export.rules, key=lambda r: r["id"]):
        if row["id"] not in rule_ids:
            continue
        try:
            rule = _convert_rule(export, row)
        except (rules.RuleError, KeyError, TypeError, AttributeError):
            continue
        placed = False
        for space_id in spaces:
            here = {a: account_ids[a] for a, c in chosen.items() if c["space_id"] == space_id}
            try:
                local = _localize(rule, here, categories[space_id])
            except KeyError:
                continue  # names an account that lives in another space or was not imported
            conn.execute(
                """INSERT INTO rules (space_id, stage, conditions_op, conditions, actions, import_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    space_id, local["stage"], local["conditions_op"],
                    json.dumps(local["conditions"]), json.dumps(local["actions"]), import_id,
                ),
            )  # fmt: skip
            placed = True
        count += placed
    return count


def _localize(rule: dict, accounts: dict, categories: dict) -> dict:
    def swap(field, value):
        table = {"account": accounts, "category": categories}.get(field)
        if table is None:
            return value
        return [table[v] for v in value] if isinstance(value, list) else table[value]

    return rule | {
        part: [i | {"value": swap(i.get("field"), i["value"])} for i in rule[part]]
        for part in ("conditions", "actions")
    }
