"""Decides on transfers and categories. The first confident answer wins:
transfer between own accounts, own rules, merchant list, learning model, else "Bitte prüfen".
"""

import json
import re
import string

from .. import texts
from ..db import placeholders, tx
from . import learner, merchants, rules
from .text import normalize

_TRANSFER_HINT = re.compile(
    r"\b(umbuchung|uebertrag|eigenuebertrag|eigenes konto|tagesgeld|"
    r"kreditkartenabrechnung|kreditkarten abrechnung|ausgleich kreditkarte|ausgleich)\b"
)


def rule_dict(row) -> dict:
    return {
        "id": row["id"],
        "stage": row["stage"],
        "conditions_op": row["conditions_op"],
        "conditions": json.loads(row["conditions"]),
        "actions": json.loads(row["actions"]),
    }


def load_rules(conn, space_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM rules WHERE space_id = ? AND enabled = 1", (space_id,))
    return rules.rank([rule_dict(r) for r in rows])


def names(conn, space_id: int) -> dict:
    found = {
        ("category", r["id"]): r["name"]
        for r in conn.execute(
            "SELECT id, shown_name(key, name) AS name FROM categories WHERE space_id = ?", (space_id,)
        )
    }
    found |= {
        ("account", r["id"]): r["name"]
        for r in conn.execute("SELECT id, name FROM accounts WHERE space_id = ?", (space_id,))
    }
    return found


def rule_input(row) -> dict:
    return {
        "payee": row["payee"],
        "imported_payee": row["raw_payee"] or row["payee"],
        # Actual keeps the bank's purpose and the user's notes in one field.
        "notes": " ".join(filter(None, (row["purpose"], row["notes"]))),
        "amount": row["amount"],
        "date": row["date"],
        "account": row["account_id"],
        "category": None,
    }


# --- transfers -----------------------------------------------------------------------------


def _reachable_accounts(conn, space_id: int) -> list:
    """Accounts of every space that shares a member with this one, i.e. 'our own' accounts."""
    return conn.execute(
        """SELECT DISTINCT a.* FROM accounts a JOIN members m ON m.space_id = a.space_id
           WHERE m.user_id IN (SELECT user_id FROM members WHERE space_id = ?)""",
        (space_id,),
    ).fetchall()


def _counterpart(conn, t, account_ids: list[int]):
    return conn.execute(
        f"""SELECT * FROM transactions
            WHERE account_id IN ({placeholders(account_ids)}) AND amount = ? AND deleted = 0
              AND +transfer_id IS NULL AND flow != 'opening' AND id != ? -- "+": the index on amounts is far better
              AND (cat_source IS NULL OR cat_source NOT IN ('manual', 'import'))
              AND abs(julianday(date) - julianday(?)) <= 5
            ORDER BY abs(julianday(date) - julianday(?)), id""",
        (*account_ids, -t["amount"], t["id"], t["date"], t["date"]),
    ).fetchall()


def link_transfer(
    conn, tx_id: int, account_id: int | None, other_id: int | None = None, only_new: bool = False
) -> None:
    """only_new: leaves alone what is already linked."""
    conn.execute(
        """UPDATE transactions SET flow = 'transfer', transfer_account_id = ?, transfer_id = ?,
           category_id = NULL, cat_source = NULL, rule_id = NULL, suggestions = '[]',
           cat_reason = 'Umbuchung zwischen eigenen Konten' WHERE id = ? AND NOT (? AND flow = 'transfer')""",
        (account_id, other_id, tx_id, only_new),
    )


def _find_transfer(conn, t, accounts: list) -> bool:
    others = {a["id"]: a for a in accounts if a["id"] != t["account_id"]}
    own = next(a for a in accounts if a["id"] == t["account_id"])
    if not others:
        return False
    target = next((a for a in others.values() if a["iban"] and a["iban"] == t["counter_iban"]), None)
    if target:
        match = _counterpart(conn, t, [target["id"]])
    else:
        found = _counterpart(conn, t, list(others))
        match = [c for c in found if own["iban"] and c["counter_iban"] == own["iban"]]
        if not match:
            text = normalize(f"{t['raw_payee']} {t['purpose']}")
            hinted = [
                c for c in found
                if _TRANSFER_HINT.search(f"{text} {normalize(c['raw_payee'] + ' ' + c['purpose'])}")
                and not (t["counter_iban"] and c["counter_iban"])  # both sides name someone else
            ]  # fmt: skip
            match = hinted if len(hinted) == 1 else []
    if match:
        other = match[0]
        link_transfer(conn, t["id"], other["account_id"], other["id"])
        link_transfer(conn, other["id"], t["account_id"], t["id"])
        conn.execute("DELETE FROM splits WHERE transaction_id IN (?, ?)", (t["id"], other["id"]))
        return True
    if target:
        link_transfer(conn, t["id"], target["id"])
        return True
    return False


# --- model ---------------------------------------------------------------------------------

_models: dict[int, tuple[tuple, learner.Model | None]] = {}


def forget_models() -> None:
    _models.clear()


def model_for(conn, space_id: int) -> learner.Model | None:
    where = """FROM transactions t JOIN accounts a ON a.id = t.account_id
        WHERE a.space_id = ? AND t.deleted = 0 AND t.flow = 'normal' AND t.category_id IS NOT NULL
          AND t.cat_source IN ('manual', 'import', 'rule')"""
    stamp = tuple(conn.execute(f"SELECT count(*), total(t.id * t.category_id) {where}", (space_id,)).fetchone())
    known = _models.get(space_id)
    if not known or known[0] != stamp:
        rows = conn.execute(f"SELECT t.* {where} ORDER BY t.date DESC", (space_id,)).fetchall()
        known = _models[space_id] = (stamp, learner.train(rows))
    return known[1]


_lower = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def _taught(conn, space_id: int) -> dict[tuple[str, int], int]:
    """How often the user has put bookings with this name into this category."""
    return {
        (r["name"], r["category_id"]): r["n"]
        for r in conn.execute(
            """SELECT lower(t.payee) AS name, t.category_id, count(*) AS n
               FROM transactions t JOIN accounts a ON a.id = t.account_id
               WHERE a.space_id = ? AND t.deleted = 0 AND t.category_id IS NOT NULL
                 AND t.cat_source IN ('manual', 'import') GROUP BY 1, 2""",
            (space_id,),
        )
    }


# --- main entry ----------------------------------------------------------------------------


def categorize(conn, tx_ids: list[int], fresh: bool = True) -> None:
    """Decides for the given transactions, except where the user has decided.

    fresh: they were just added, so look for transfers and let rules write notes.
    """
    if not tx_ids:
        return
    by_space: dict[int, list] = {}
    for start in range(0, len(tx_ids), 500):
        part = tx_ids[start : start + 500]
        for row in conn.execute(
            f"""SELECT t.*, a.space_id, a.kind AS account_kind FROM transactions t
                JOIN accounts a ON a.id = t.account_id WHERE t.id IN ({placeholders(part)}) AND t.deleted = 0
                  AND t.flow != 'opening' AND (t.cat_source IS NULL OR t.cat_source NOT IN ('manual', 'import'))
                ORDER BY t.date, t.id""",
            part,
        ):
            by_space.setdefault(row["space_id"], []).append(row)
    with tx(conn):
        for space_id, rows in by_space.items():
            _categorize_space(conn, space_id, rows, fresh)


def _categorize_space(conn, space_id: int, rows: list, fresh: bool) -> None:
    accounts = _reachable_accounts(conn, space_id) if fresh else []
    ranked = load_rules(conn, space_id)
    shown = names(conn, space_id)
    cats = conn.execute(
        "SELECT id, key, also, kind FROM categories WHERE space_id = ? AND hidden = 0", (space_id,)
    ).fetchall()
    by_key = {key: c["id"] for c in cats for key in (c["key"], *c["also"].split()) if key}
    visible = {c["id"] for c in cats}
    model = model_for(conn, space_id)
    lessons = _taught(conn, space_id)

    for t in rows:
        # Linked while handling an earlier row of this batch?
        flow = conn.execute("SELECT flow, transfer_id FROM transactions WHERE id = ?", (t["id"],)).fetchone()
        if flow["transfer_id"] or (fresh and _find_transfer(conn, t, accounts)):
            continue
        if flow["flow"] == "transfer":
            if not fresh:
                continue
            conn.execute(
                "UPDATE transactions SET flow = 'normal', transfer_account_id = NULL WHERE id = ?", (t["id"],)
            )

        result = rules.apply(ranked, rule_input(t))
        payee = result["payee"] or t["payee"]
        notes = t["notes"]
        given = rule_input(t)["notes"]
        if fresh and result["notes"] != given:
            # Rules see purpose and notes as one text; only what they added belongs to the notes.
            start, found, end = result["notes"].partition(given) if given else (result["notes"], True, "")
            notes = f"{start}{end}".strip() if found else result["notes"]

        category = source = rule_id = None
        reason, suggestions = "", []
        targets = [p["category"] for p in result["splits"]] or [result["category"]]
        if result["rule"] and all(("category", c) in shown for c in targets):
            category, source, rule_id = result["category"], "rule", result["rule"]["id"]
            with texts.speaking("de"):  # like everything in the database
                reason = "Regel: " + rules.describe(result["rule"], shown)
        else:
            result["splits"] = []
            hit = merchants.lookup(payee, t["purpose"], t["amount"])
            hit = hit or merchants.lookup(t["raw_payee"], "", t["amount"])
            ranked_model = model.scores(learner.features({**dict(t), "payee": payee})) if model else []
            ranked_model = [(p, c) for p, c in ranked_model if c in visible]
            sure = ranked_model and ranked_model[0][0] >= model.threshold
            # What the user taught for this very name beats the general list.
            taught = sure and lessons.get((payee.translate(_lower), ranked_model[0][1]))
            if hit and hit[0] in by_key and not taught:
                category, source = by_key[hit[0]], "merchant"
                reason = f"Händlerliste: „{hit[1]}“"
            elif sure:
                category, source = ranked_model[0][1], "model"
                reason = (
                    f"Gelernt: {taught} frühere Umsätze mit „{payee}“ sind so eingeordnet"
                    if taught
                    else "Gelernt aus ähnlichen Umsätzen"
                )
            else:
                suggestions = [c for p, c in ranked_model if p >= 0.05][:3]

        conn.execute(
            """UPDATE transactions SET payee = ?, notes = ?, category_id = ?, cat_source = ?, cat_reason = ?,
               rule_id = ?, suggestions = ? WHERE id = ?""",
            (payee, notes, category, source, reason, rule_id, json.dumps(suggestions), t["id"]),
        )
        conn.execute("DELETE FROM splits WHERE transaction_id = ?", (t["id"],))
        conn.executemany(
            "INSERT INTO splits (transaction_id, category_id, amount, note) VALUES (?, ?, ?, ?)",
            [(t["id"], s["category"], s["amount"], s["note"]) for s in result["splits"]],
        )


def recategorize_open(conn, space_id: int, changed_rule: int | None = None) -> int:
    """After a new rule or correction: look again at everything the user has not decided.

    changed_rule: what it has decided so far must not teach the model, or its effect would stay.
    """
    ids = [
        r[0]
        for r in conn.execute(
            """SELECT t.id FROM transactions t JOIN accounts a ON a.id = t.account_id
               WHERE a.space_id = ? AND t.deleted = 0 AND t.flow = 'normal'
                 AND (t.cat_source IS NULL OR t.cat_source IN ('rule', 'merchant', 'model'))""",
            (space_id,),
        )
    ]
    before = {r["id"]: r["category_id"] for r in _categories_of(conn, ids)}
    if changed_rule is not None:
        conn.execute(
            """UPDATE transactions SET category_id = NULL, cat_source = NULL, rule_id = NULL
               WHERE rule_id = ? AND cat_source = 'rule'""",
            (changed_rule,),
        )
    categorize(conn, ids, fresh=False)
    after = {r["id"]: r["category_id"] for r in _categories_of(conn, ids)}
    return sum(before[i] != after[i] for i in ids)


def _categories_of(conn, ids: list[int]) -> list:
    rows = []
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        rows += conn.execute(f"SELECT id, category_id FROM transactions WHERE id IN ({placeholders(part)})", part)
    return rows


def needs_review_sql() -> str:
    """A transaction is open when nothing decided its category, or when it may be a duplicate.

    Needs its account as "a": where nothing is counted, nobody has to sort anything.
    """
    return """(t.deleted = 0 AND (t.dup_of IS NOT NULL OR (a.in_stats = 1 AND t.flow = 'normal' AND t.category_id IS NULL
        AND t.cat_source IS NULL AND NOT EXISTS (SELECT 1 FROM splits s WHERE s.transaction_id = t.id))))"""
