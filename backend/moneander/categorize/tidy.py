"""Finds categories that mean the same, which is usual after an import from another app, and merges them."""

import json
from collections import Counter
from itertools import combinations

from ..texts import tr
from . import defaults
from .text import normalize

_ENDINGS = ("", "e", "n", "s", "en", "er")


def look(conn, space_id: int) -> dict:
    """The visible categories with the payees they are used for most, and pairs that look like the same."""
    cats = [
        dict(r)
        for r in conn.execute(
            "SELECT id, key, also, shown_name(key, name) AS name, kind FROM categories WHERE space_id = ? AND hidden = 0",
            (space_id,),
        )
    ]
    payees: dict[int, Counter] = {c["id"]: Counter() for c in cats}
    for r in conn.execute(
        """SELECT t.category_id, t.payee, count(*) AS n FROM transactions t JOIN accounts a ON a.id = t.account_id
           WHERE a.space_id = ? AND t.deleted = 0 AND t.category_id IS NOT NULL GROUP BY 1, 2""",
        (space_id,),
    ):
        if r["category_id"] in payees:
            payees[r["category_id"]][r["payee"]] = r["n"]
    apart = [
        [r["a"], r["b"]]
        for r in conn.execute(
            "SELECT a, b FROM kept_apart JOIN categories c ON c.id = a WHERE c.space_id = ?", (space_id,)
        )
    ]
    cats.sort(key=lambda c: (-payees[c["id"]].total(), c["id"]))
    pairs, going = [], set()
    for keep, drop in combinations(cats, 2):
        # The default ones differ from each other on purpose.
        if keep["kind"] != drop["kind"] or keep["key"] and drop["key"] or going & {keep["id"], drop["id"]}:
            continue
        reason = _reason(keep, drop, payees)
        if reason and sorted((keep["id"], drop["id"])) not in apart:
            pairs.append({"keep": keep["id"], "drop": drop["id"], "reason": reason})
            going.add(drop["id"])
    return {
        "pairs": pairs,
        "apart": apart,
        "categories": [
            {"id": c["id"], "own": not c["key"], "payees": [p for p, _ in payees[c["id"]].most_common(4) if p][:3]}
            for c in cats
        ],
    }


def _reason(one: dict, other: dict, payees: dict[int, Counter]) -> str | None:
    if _meanings(one) & _meanings(other) or _same_name(one["name"], other["name"]):
        return tr("Die Namen meinen dasselbe.")
    a, b = payees[one["id"]], payees[other["id"]]
    both = [(min(a[p] / a.total(), b[p] / b.total()), p) for p in a.keys() & b.keys() if p]
    # A few bookings at the same shop prove nothing; mostly the same shops do.
    if len(both) >= 2 and min(a.total(), b.total()) >= 4 and sum(part for part, _ in both) >= 0.4:
        first, second = [p for _, p in sorted(both, reverse=True)[:2]]
        return tr(f"Beide haben Umsätze bei {first} und {second}.")
    return None


def _meanings(c: dict) -> set[str]:
    return {k for k in (c["key"] or defaults.guess_key(c["name"], c["kind"]), *c["also"].split()) if k}


def _same_name(one: str, other: str) -> bool:
    """'Reise' and 'Reisen', 'Auto' and 'AUTOS'"""
    short, long = sorted((normalize(n).replace(" ", "") for n in (one, other)), key=len)
    return len(short) > 2 and long.startswith(short) and long[len(short) :] in _ENDINGS


def merge(conn, old, new) -> None:
    """Everything that belongs to the one category goes to the other, and the first one is gone."""
    swap = (new["id"], old["id"])
    for table in ("transactions", "splits", "shares"):
        conn.execute(f"UPDATE {table} SET category_id = ? WHERE category_id = ?", swap)
    conn.execute(
        """UPDATE transactions SET suggestions = (SELECT json_group_array(DISTINCT iif(value = ?2, ?1, value))
             FROM json_each(suggestions))
           WHERE EXISTS (SELECT 1 FROM json_each(suggestions) WHERE value = ?2)""",
        swap,
    )
    for r in conn.execute("SELECT * FROM rules WHERE space_id = ?", (old["space_id"],)).fetchall():
        parts = [json.loads(r["conditions"]), json.loads(r["actions"])]
        if sum(_replace(p, *swap) for part in parts for p in part if p.get("field") == "category"):
            conn.execute(
                "UPDATE rules SET conditions = ?, actions = ? WHERE id = ?", (*map(json.dumps, parts), r["id"])
            )
    key = new["key"] or old["key"]
    also = " ".join(k for k in (new["also"], old["key"] if old["key"] != key else "", old["also"]) if k)
    limits = [c["month_limit"] for c in (old, new) if c["month_limit"]]
    conn.execute("DELETE FROM categories WHERE id = ?", (old["id"],))
    conn.execute(
        # Undoing an import must not take away what now stands for a category from before.
        """UPDATE categories SET key = ?, also = ?, month_limit = ?, import_id = iif(? IS NULL, NULL, import_id)
           WHERE id = ?""",
        (key, also, sum(limits) if limits and new["kind"] == "expense" else None, old["import_id"], new["id"]),
    )


def _replace(part: dict, new: int, old: int) -> bool:
    value = part.get("value")
    if isinstance(value, list) and old in value:
        part["value"] = list(dict.fromkeys(new if v == old else v for v in value))
    elif value == old:
        part["value"] = new
    else:
        return False
    return True
