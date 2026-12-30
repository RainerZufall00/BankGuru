"""Finds what is paid regularly: rent, insurance, phone, subscriptions, but also the salary.

Nothing is stored except what the user says about a contract (contract_choices). The contracts
themselves are read from the bookings every time, so a new import or a correction is enough.
"""

import calendar
import itertools
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from .categorize.text import normalize, words
from .db import placeholders

LOOK_BACK_DAYS = 3 * 366
# months: (days between two payments, how much earlier or later still counts)
RHYTHMS = {1: (30.44, 7), 2: (60.9, 9), 3: (91.3, 12), 6: (182.6, 16), 12: (365.25, 25)}
# One creditor that collects for thousands of shops.
_COLLECTORS = re.compile(r"\b(paypal|klarna|amazon|adyen|stripe|mollie|riverty|afterpay|ratepay|unzer|lemonway)\b")
# Here people come back often without having a contract, so the amount must stay the same.
_SHOPPING = {"groceries", "dining", "drugstore", "mobility", "clothing", "shopping", "home", "cash", "gifts", "travel",
             "transit", "leisure", "health", "kids", "pets"}  # fmt: skip
_BINDING = {
    "insurance",
    "energy",
    "telecom",
    "subscriptions",
    "housing",
    "loans",
    "education",
    "salary",
    "pension",
    "rental_income",
    "child_benefit",
}


@dataclass
class Contract:
    rows: list  # by date
    months: int
    choice: dict | None

    @property
    def last(self):
        return self.rows[-1]


def _rows(conn, spaces: list[int]) -> list:
    if not spaces:
        return []
    return conn.execute(
        f"""SELECT t.id, t.date, t.amount, t.payee, t.creditor_id, t.account_id, a.space_id, a.name AS account,
               shown_name(c.key, c.name) AS category, c.key, x.transaction_id AS chosen, x.name AS own_name, x.months, x.hidden, x.spread,
               (SELECT max(date) FROM transactions n WHERE n.account_id = a.id AND n.deleted = 0) AS newest
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN contract_choices x ON x.transaction_id = t.id
            WHERE a.space_id IN ({placeholders(spaces)}) AND a.kind != 'depot' AND a.closed = 0 AND t.deleted = 0
              AND t.flow = 'normal' AND t.dup_of IS NULL AND t.amount != 0 AND t.date >= ?
            ORDER BY t.date, t.id""",
        (*spaces, str(date.today() - timedelta(days=LOOK_BACK_DAYS))),
    ).fetchall()


def _groups(rows: list) -> list[list]:
    """Bookings with the same other side. The creditor id keeps them together when the name changes."""
    names = {r["id"]: " ".join(words(r["payee"])) or normalize(r["payee"]) for r in rows}
    creditor: dict[tuple, str] = {}
    for r in rows:
        if r["creditor_id"] and not _COLLECTORS.search(normalize(r["payee"])):
            creditor[r["space_id"], names[r["id"]]] = r["creditor_id"]
    shops = Counter(creditor.values())
    result = defaultdict(list)
    for r in rows:
        name = names[r["id"]]
        if not name:
            continue
        who = creditor.get((r["space_id"], name))
        # Many names under one id: a payment service that is not in the list above.
        result[r["space_id"], r["amount"] > 0, who if who and shops[who] <= 3 else name].append(r)
    return list(result.values())


def _rhythm(rows: list) -> int | None:
    """Months between the payments, or None when there is no rhythm."""
    days = [date.fromisoformat(r["date"]) for r in rows]
    gaps = [(b - a).days for a, b in itertools.pairwise(days)]
    for months, (length, slack) in RHYTHMS.items():
        steps = [max(1, round(g / length)) for g in gaps]
        # A payment may be missing now and then, for example when nothing was imported.
        fits = gaps and all(abs(g - n * length) <= slack for g, n in zip(gaps, steps))
        if fits and steps.count(1) >= 0.75 * len(steps) and max(steps) <= 3:
            return months
    return None


def _close(a: int, b: int, by: float) -> bool:
    return abs(a - b) <= by * max(abs(a), abs(b))


def _convincing(rows: list, months: int) -> bool:
    amounts = [abs(r["amount"]) for r in rows]
    same = sum(_close(a, b, 0.02) for a, b in itertools.pairwise(amounts)) / (len(amounts) - 1)
    key = rows[-1]["key"]
    if key in _SHOPPING and not rows[-1]["creditor_id"] and same < 0.7:
        return False
    if key in _SHOPPING and same < 0.5:
        return False
    if max(amounts) > 3 * min(amounts):
        return False
    if rows[-1]["amount"] > 0 and same < 0.7 and key != "salary":
        return False  # money from friends, refunds
    if months == 1:
        return len(rows) >= 3
    binding = key in _BINDING or bool(rows[-1]["creditor_id"])
    # The further apart, the more likely two payments only look regular.
    return len(rows) >= (2 if binding else 4 if months < 6 else 3) and (binding or same >= 0.7)


def _series(rows: list) -> list[tuple[list, int]]:
    """Contracts within one group; the same insurer may collect for two of them."""
    if len(rows) < 2:
        return []
    if (months := _rhythm(rows)) and _convincing(rows, months):
        return [(rows, months)]
    parts: list[list] = []
    for r in rows:
        near = [p for p in parts if _close(p[-1]["amount"], r["amount"], 0.2)]
        if near:
            min(near, key=lambda p: abs(p[-1]["amount"] - r["amount"])).append(r)
        else:
            parts.append([r])
    if len(parts) == 1:
        return []
    return [(p, months) for p in parts if len(p) > 1 and (months := _rhythm(p)) and _convincing(p, months)]


def find(conn, spaces: list[int]) -> list[Contract]:
    result = []
    for group in _groups(_rows(conn, spaces)):
        found = _series(group)
        used = {r["id"] for rows, _ in found for r in rows}
        for r in group:  # the user knows about one that is not obvious
            if r["months"] and r["id"] not in used:
                rows = [x for x in group if x["id"] not in used and _close(x["amount"], r["amount"], 0.2)]
                found.append((rows, r["months"]))
                used |= {x["id"] for x in rows}
        for rows, months in found:
            choice = next((r for r in reversed(rows) if r["chosen"]), None)
            result.append(Contract(rows, (choice and choice["months"]) or months, choice and dict(choice)))
    return result


def add_months(day: date, months: int, wanted: int | None = None) -> date:
    y, m = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(y, m + 1, min(wanted or day.day, calendar.monthrange(y, m + 1)[1]))


def describe(c: Contract, today: date | None = None) -> dict:
    today = today or date.today()
    last = date.fromisoformat(c.last["date"])
    amounts = [r["amount"] for r in c.rows]
    # A single new amount after equal ones is a new price; amounts that always differ are averaged.
    steady = (
        len(amounts) < 2
        or c.months >= 6
        or _close(amounts[-1], amounts[-2], 0.02)
        or amounts[-2:-1] == amounts[-3:-2]
    )
    amount = amounts[-1] if steady else round(median(amounts[-3:]))
    # The usual day; the last booking may have slipped behind a weekend.
    usual = round(median(date.fromisoformat(r["date"]).day for r in c.rows[-6:])) if c.months < 12 else last.day
    if abs(usual - last.day) > 5:
        usual = last.day
    due = add_months(last, c.months, usual)
    slack = timedelta(days=RHYTHMS[c.months][1] + 3)
    ended = due + slack < min(today, date.fromisoformat(c.last["newest"]))
    # Without fresh bookings nobody knows whether it was paid meanwhile.
    while due < today - timedelta(days=5):
        due = add_months(due, c.months, usual)
    change = None
    if amounts[-1] < 0:
        for i in range(len(amounts) - 1, 1, -1):
            if amounts[i] != amounts[i - 1]:
                before = amounts[i - 1]
                # Only a real price change: steady before and since.
                if before == amounts[i - 2] and len(set(amounts[i:])) == 1:
                    change = {"before": before, "since": c.rows[i]["date"]}
                break
    choice = c.choice or {}
    return {
        "id": c.last["id"],
        "name": choice.get("own_name") or c.last["payee"],
        "category": c.last["category"],
        "account": c.last["account"],
        "space_id": c.last["space_id"],
        "amount": amount,
        "months": c.months,
        "monthly": round(amount / c.months),
        "steady": steady,
        "next": None if ended else str(due),
        "last": c.last["date"],
        "count": len(c.rows),
        "change": change,
        "ended": ended,
        "hidden": bool(choice.get("hidden")),
        "spread": None if choice.get("spread") is None else bool(choice["spread"]),
        "payments": [{"date": r["date"], "amount": r["amount"]} for r in c.rows[-12:]],
    }


def listing(conn, spaces: list[int]) -> list[dict]:
    return sorted((describe(c) for c in find(conn, spaces)), key=lambda c: (c["next"] or "9", c["name"]))


def spread(conn, spaces: list[int]) -> None:
    """Every payment of a contract that the user spreads over its months gets marked, new ones, too."""
    own = f"account_id IN (SELECT id FROM accounts WHERE space_id IN ({placeholders(spaces)}))"
    if not conn.execute(
        f"""SELECT 1 FROM transactions t LEFT JOIN contract_choices x ON x.transaction_id = t.id
            WHERE {own} AND (t.spread IS NOT NULL OR x.spread = 1) LIMIT 1""",
        spaces,
    ).fetchone():
        return
    since = str(date.today() - timedelta(days=LOOK_BACK_DAYS))  # nothing is known about older ones
    conn.execute(f"UPDATE transactions SET spread = NULL WHERE {own} AND date >= ?", (*spaces, since))
    for c in find(conn, spaces):
        if c.choice and c.choice["spread"] and c.months > 1:
            conn.executemany(
                "UPDATE transactions SET spread = ? WHERE id = ?", [(c.months, r["id"]) for r in c.rows]
            )


def coming(conn, spaces: list[int]) -> list[dict]:
    """What is still to be paid this month."""
    today = date.today()
    end = str(today.replace(day=calendar.monthrange(today.year, today.month)[1]))
    return [
        {k: c[k] for k in ("id", "name", "amount", "steady", "next")}
        for c in listing(conn, spaces)
        if c["amount"] < 0 and not c["hidden"] and c["next"] and c["next"] <= end
    ]
