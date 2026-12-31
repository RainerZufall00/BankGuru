"""Everything a person can see, in open formats: bookings as CSV, all of it as JSON.

The formats are described in docs/export.md. Column and field names are part of them: add, never rename.
"""

import csv
import io
import json
from datetime import UTC, datetime

from . import __version__
from .db import placeholders

COLUMNS = {  # name -> heading in the version for a German Excel
    "date": "Datum",
    "account": "Konto",
    "payee": "Empfänger",
    "purpose": "Verwendungszweck",
    "notes": "Notiz",
    "category": "Kategorie",
    "type": "Art",
    "amount": "Betrag",
    "currency": "Währung",
    "tags": "Tags",
    "space": "Bereich",
    "account_iban": "IBAN des Kontos",
    "counter_iban": "IBAN Gegenkonto",
    "transfer_account": "Umbuchung mit",
    "booking_text": "Buchungstext",
    "moneander_id": "Moneander-ID",
}


def _bookings(conn, spaces: list[int]) -> list[dict]:
    rows = conn.execute(
        f"""SELECT t.*, a.name AS account, a.iban AS account_iban, a.currency, a.space_id, s.name AS space,
              shown_name(c.key, c.name) AS category, o.name AS transfer_account
            FROM transactions t JOIN accounts a ON a.id = t.account_id JOIN spaces s ON s.id = a.space_id
            LEFT JOIN categories c ON c.id = t.category_id LEFT JOIN accounts o ON o.id = t.transfer_account_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND t.deleted = 0 ORDER BY t.date, t.id""",
        spaces,
    ).fetchall()
    result = {r["id"]: dict(r) | {"splits": [], "tags": []} for r in rows}
    # The other side of a transfer may lie in a space that this person cannot see.
    seen = {
        r[0] for r in conn.execute(f"SELECT id FROM accounts WHERE space_id IN ({placeholders(spaces)})", spaces)
    }
    for t in result.values():
        if t["transfer_account_id"] not in seen:
            t["transfer_account_id"] = t["transfer_account"] = None
        if t["transfer_id"] not in result:
            t["transfer_id"] = None
    for s in conn.execute(
        "SELECT s.*, shown_name(c.key, c.name) AS category FROM splits s LEFT JOIN categories c ON c.id = s.category_id"
    ):
        if s["transaction_id"] in result:
            result[s["transaction_id"]]["splits"].append(s)
    for g in conn.execute(
        f"""SELECT x.transaction_id, g.id, g.name FROM tagged x JOIN tags g ON g.id = x.tag_id
            WHERE x.skipped = 0 AND g.space_id IN ({placeholders(spaces)}) ORDER BY g.name""",
        spaces,
    ):
        if g["transaction_id"] in result:
            result[g["transaction_id"]]["tags"].append(g)
    return list(result.values())


def as_csv(conn, spaces: list[int], excel: bool = False) -> bytes:
    """One line for each part of a divided booking, so that sums by category are right.

    excel: as a German Excel wants it, which does not understand commas between columns.
    """
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";" if excel else ",")
    writer.writerow(COLUMNS.values() if excel else COLUMNS)
    for t in _bookings(conn, spaces):
        for part in t["splits"] or [None]:
            line = t | {
                "type": t["flow"],
                "tags": ", ".join(g["name"] for g in t["tags"]),
                "moneander_id": t["id"],
            }
            if part:
                notes = " · ".join(n for n in (t["notes"], part["note"]) if n)
                line |= {"category": part["category"], "amount": part["amount"], "notes": notes}
            line = {k: _harmless(line[k] or "") for k in COLUMNS} | {"amount": f"{line['amount'] / 100:.2f}"}
            if excel:
                line["amount"] = line["amount"].replace(".", ",")
            writer.writerow(line.values())
    # Without the mark Excel takes umlauts for something else.
    return out.getvalue().encode("utf-8-sig")


def _harmless(value):
    """A spreadsheet would run a text like =HYPERLINK(...), and senders choose the text of a booking."""
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _euros(cents: int | None) -> float | None:
    return None if cents is None else cents / 100


def as_json(conn, spaces: list[int]) -> bytes:
    marks = placeholders(spaces)

    def rows(sql: str) -> list[dict]:
        return [dict(r) for r in conn.execute(sql.format(f"IN ({marks})"), spaces)]

    def of(items: list[dict], key: str) -> dict[int, list[dict]]:
        found: dict[int, list[dict]] = {}
        for item in items:
            found.setdefault(item.pop(key), []).append(item)
        return found

    in_accounts = "account_id IN (SELECT id FROM accounts WHERE space_id {})"
    holdings = of(rows(f"SELECT * FROM holdings WHERE {in_accounts}"), "account_id")
    trades = of(
        rows(
            f"SELECT account_id, date, isin, name, shares, price, amount FROM trades WHERE {in_accounts} ORDER BY date, id"
        ),
        "account_id",
    )
    prices = of(
        rows(f"SELECT account_id, isin, date, price FROM prices WHERE {in_accounts} ORDER BY date"), "account_id"
    )
    balances = of(
        rows(f"SELECT account_id, date, balance FROM balance_history WHERE {in_accounts} ORDER BY date"),
        "account_id",
    )
    for h in (h for found in holdings.values() for h in found):
        h |= {"value": _euros(h["value"]), "cost": _euros(h["cost"])}
    for x in (x for found in trades.values() for x in found):
        x["amount"] = _euros(x["amount"])
    for b in (b for found in balances.values() for b in found):
        b["balance"] = _euros(b["balance"])

    result = {
        "format": "moneander-export",
        "version": 1,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "created_by": f"Moneander {__version__}",
        "spaces": [
            s | {"shared": bool(s["shared"]), "month_limit": _euros(s["month_limit"])}
            for s in rows("SELECT id, name, shared, month_limit FROM spaces WHERE id {} ORDER BY id")
        ],
        "accounts": [
            a
            | {
                "balance": _euros(a["balance"]),
                "in_stats": bool(a["in_stats"]),
                "closed": bool(a["closed"]),
                "balances": balances.get(a["id"], []),
                "holdings": holdings.get(a["id"], []),
                "trades": trades.get(a["id"], []),
                "prices": prices.get(a["id"], []),
            }
            for a in rows(
                """SELECT id, space_id, name, kind, iban, currency, balance, balance_at, in_stats, closed
                   FROM accounts WHERE space_id {} ORDER BY id"""
            )
        ],
        "categories": [
            c | {"hidden": bool(c["hidden"]), "month_limit": _euros(c["month_limit"])}
            for c in rows(
                """SELECT id, space_id, key, shown_name(key, name) AS name, kind, hidden, month_limit FROM categories
                   WHERE space_id {} ORDER BY space_id, sort, id"""
            )
        ],
        "rules": [
            r
            | {
                "enabled": bool(r["enabled"]),
                "conditions": json.loads(r["conditions"]),
                "actions": json.loads(r["actions"]),
            }
            for r in rows(
                "SELECT id, space_id, stage, conditions_op, conditions, actions, enabled FROM rules WHERE space_id {}"
            )
        ],
        "tags": [
            g | {"separate": bool(g["separate"])}
            for g in rows("SELECT id, space_id, name, separate, start, end FROM tags WHERE space_id {}")
        ],
        "transactions": [
            {k: t[k] for k in ("id", "account_id", "date", "payee", "purpose", "notes")}
            | {
                "amount": _euros(t["amount"]),
                "type": t["flow"],
                "category_id": t["category_id"],
                "category_source": t["cat_source"],
                "splits": [
                    {"category_id": s["category_id"], "amount": _euros(s["amount"]), "note": s["note"]}
                    for s in t["splits"]
                ],
                "tag_ids": [g["id"] for g in t["tags"]],
                "transfer_account_id": t["transfer_account_id"],
                "transfer_id": t["transfer_id"],
                "reserves": None if t["shifted"] is None else bool(t["shifted"]),
                "raw_payee": t["raw_payee"],
                "counter_iban": t["counter_iban"],
                "creditor_id": t["creditor_id"],
                "booking_text": t["booking_text"],
            }
            for t in _bookings(conn, spaces)
        ],
        "contracts": [
            c | {"hidden": bool(c["hidden"]), "spread": bool(c["spread"])}  # the term as the user has entered it
            for c in rows(
                f"""SELECT * FROM contract_choices WHERE transaction_id IN
                    (SELECT id FROM transactions WHERE deleted = 0 AND {in_accounts})"""
            )
        ],
    }
    # Bookings that also count in another of these spaces.
    result["shares"] = [
        dict(r)
        for r in conn.execute(
            f"""SELECT transaction_id, space_id, category_id FROM shares WHERE space_id IN ({marks})
                AND transaction_id IN (SELECT id FROM transactions WHERE deleted = 0 AND {in_accounts.format(f"IN ({marks})")})""",
            (*spaces, *spaces),
        )
    ]
    return json.dumps(result, ensure_ascii=False, indent=1).encode()
