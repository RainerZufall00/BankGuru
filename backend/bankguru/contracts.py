"""Finds what is paid regularly: rent, insurance, phone, subscriptions, but also the salary.

Nothing is stored except what the user says about a contract (contract_choices). The contracts
themselves are read from the bookings every time, so a new import or a correction is enough.

What is still to come this month follows from them and from standing orders between the accounts.
"""

import calendar
import itertools
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from .categorize.text import normalize, words
from .db import SAVING_KINDS, SPENDING_KINDS, placeholders
from .texts import tr

LOOK_BACK_DAYS = 3 * 366
LATE = timedelta(days=5)  # a payment that is overdue may still come
REMIND = timedelta(days=30)  # before the last day to cancel
TERM = ("term_until", "renews", "notice", "notice_unit", "cancelled", "kept")  # as in the database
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

    @property
    def spread(self) -> bool:
        return bool(self.choice and self.choice["spread"] and self.months > 1)

    def dues(self, start: date):
        """The days of the next payments, not before start."""
        last = date.fromisoformat(self.last["date"])
        # The usual day; the last booking may have slipped behind a weekend.
        usual = last.day
        if self.months < 12:
            usual = round(median(date.fromisoformat(r["date"]).day for r in self.rows[-6:]))
        if abs(usual - last.day) > 5:
            usual = last.day
        for n in itertools.count(1):
            if (due := add_months(last, n * self.months, usual)) >= start:
                yield due


def _rows(conn, spaces: list[int]) -> list:
    if not spaces:
        return []
    return conn.execute(
        f"""SELECT t.id, t.date, t.amount, t.payee, t.creditor_id, t.account_id, a.space_id, a.name AS account,
               a.in_stats, shown_name(c.key, c.name) AS category, c.key, x.transaction_id AS chosen,
               x.name AS own_name, x.months, x.hidden, x.spread, {", ".join(f"x.{k}" for k in TERM)},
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
    amounts = [r["amount"] for r in c.rows]
    # A single new amount after equal ones is a new price; amounts that always differ are averaged.
    steady = (
        len(amounts) < 2
        or c.months >= 6
        or _close(amounts[-1], amounts[-2], 0.02)
        or amounts[-2:-1] == amounts[-3:-2]
    )
    amount = amounts[-1] if steady else round(median(amounts[-3:]))
    slack = timedelta(days=RHYTHMS[c.months][1] + 3)
    ended = next(c.dues(date.min)) + slack < min(today, date.fromisoformat(c.last["newest"]))
    # Without fresh bookings nobody knows whether it was paid meanwhile.
    due = next(c.dues(today - LATE))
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
    runs = term(choice, today)
    if runs and runs["stops"] and str(due) > runs["end"]:
        due = None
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
        "next": None if ended or not due else str(due),
        "last": c.last["date"],
        "count": len(c.rows),
        "change": change,
        "ended": ended,
        "hidden": bool(choice.get("hidden")),
        "spread": None if choice.get("spread") is None else bool(choice["spread"]),
        "term": runs,
        "payments": [{"date": r["date"], "amount": r["amount"]} for r in c.rows[-12:]],
    }


def term(choice: dict, today: date | None = None) -> dict | None:
    """How long a contract runs and until when it can be cancelled; None when the user has not told."""
    today = today or date.today()
    if not choice.get("term_until"):
        return None
    until, renews = date.fromisoformat(choice["term_until"]), choice["renews"]

    def deadline(end: date) -> date:
        if choice["notice_unit"] == "months":
            return add_months(end, -choice["notice"])
        return end - timedelta(days=choice["notice"] * (7 if choice["notice_unit"] == "weeks" else 1))

    end, cancelled = until, choice["cancelled"]
    if cancelled:
        end = date.fromisoformat(cancelled)
    elif renews:
        for n in itertools.count(1):
            if deadline(end) >= today:
                break
            end = add_months(until, n * renews)
    last_day = deadline(end)
    # Whoever can leave every month needs no reminder.
    remind = (renews > 1 or renews == 1 and end == until) and not cancelled and choice["kept"] != str(end)
    return {
        "until": str(until),
        "renews": renews,
        "notice": choice["notice"],
        "unit": choice["notice_unit"],
        "end": str(end),
        "deadline": None if cancelled or not renews else str(last_day),
        "stops": bool(cancelled) or not renews,
        "cancelled": bool(cancelled),
        "remind": remind and last_day - REMIND <= today,
    }


def listing(conn, spaces: list[int]) -> list[dict]:
    return sorted((describe(c) for c in find(conn, spaces)), key=lambda c: (c["next"] or "9", c["name"]))


def deadlines(found: list[Contract]) -> list[dict]:
    """The contracts that have to be cancelled soon, or they go on."""
    soon = [
        c for c in map(describe, found) if c["term"] and c["term"]["remind"] and not c["hidden"] and not c["ended"]
    ]
    return [
        {k: c[k] for k in ("id", "name", "space_id")} | {k: c["term"][k] for k in ("deadline", "end", "renews")}
        for c in sorted(soon, key=lambda c: c["term"]["deadline"])
    ]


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
        if c.spread:
            conn.executemany(
                "UPDATE transactions SET spread = ? WHERE id = ?", [(c.months, r["id"]) for r in c.rows]
            )


def _standing_orders(conn, spaces: list[int], known: list[int]) -> list[Contract]:
    """Money that regularly goes to savings or to a space outside the view, or comes from there.

    known: the spaces of the user; accounts of others stay nameless.
    """
    if not spaces:
        return []
    marks = placeholders(spaces)
    groups = defaultdict(list)
    for r in conn.execute(
        f"""SELECT t.id, t.date, t.amount, t.account_id, a.space_id, a.name AS account, 1 AS in_stats, t.transfer_account_id,
               CASE WHEN ta.space_id IN ({placeholders(known)}) THEN ta.name ELSE ? END AS payee,
               NULL AS creditor_id, NULL AS key, NULL AS category, NULL AS months,
               (SELECT max(date) FROM transactions n WHERE n.account_id = a.id AND n.deleted = 0) AS newest
            FROM transactions t JOIN accounts a ON a.id = t.account_id JOIN accounts ta ON ta.id = t.transfer_account_id
            WHERE a.space_id IN ({marks}) AND a.in_stats = 1 AND a.closed = 0 AND ta.closed = 0
              AND a.kind IN ({placeholders(SPENDING_KINDS)}) AND t.deleted = 0 AND t.dup_of IS NULL
              AND t.flow = 'transfer' AND t.shifted IS NOT 1 AND t.date >= ?
              AND (ta.space_id NOT IN ({marks}) OR t.amount < 0 AND ta.kind IN ({placeholders(SAVING_KINDS)}))
            ORDER BY t.date, t.id""",
        (
            *known, tr("Anderer Bereich"), *spaces, *SPENDING_KINDS, str(date.today() - timedelta(days=LOOK_BACK_DAYS)),
            *spaces, *SAVING_KINDS,
        ),
    ):  # fmt: skip
        groups[r["account_id"], r["transfer_account_id"], r["amount"] > 0].append(r)
    return [Contract(rows, months, None) for group in groups.values() for rows, months in _series(group)]


def coming(conn, spaces: list[int], found: list[Contract], known: list[int]) -> list[dict]:
    """What is still to be paid or received this month, on the accounts that count.

    counts: what it changes in the month, less than the amount when it is spread.
    """
    today = date.today()
    first = today.replace(day=1)
    end = first.replace(day=calendar.monthrange(today.year, today.month)[1])
    result = []
    for transfer, c in [(False, c) for c in found] + [(True, c) for c in _standing_orders(conn, spaces, known)]:
        info = describe(c, today)
        if info["hidden"] or info["ended"] or not c.last["in_stats"]:
            continue
        stop = date.fromisoformat(info["term"]["end"]) if info["term"] and info["term"]["stops"] else end
        # Bookings that were not fetched yet are still missing in the month, too.
        newest = date.fromisoformat(c.last["newest"])
        start = min(today, newest) - LATE if newest >= first else first
        for due in itertools.takewhile(min(end, stop).__ge__, c.dues(start)):
            result.append(
                {k: info[k] for k in ("id", "name", "amount", "steady")}
                | {
                    "next": str(due),
                    "transfer": transfer,
                    "counts": info["amount"] // c.months if c.spread else info["amount"],
                }
            )
    return sorted(result, key=lambda x: (x["next"], x["name"]))


def forecast(month: dict, due: list[dict]) -> dict | None:
    """What of the month is really free: what is left now, with everything that is still to come."""
    if not any(x["counts"] for x in due):
        return None
    now = month["left"] if month["left"] > 0 else -month["from_balance"]
    income = sum(x["counts"] for x in due if x["counts"] > 0)
    costs = -sum(x["counts"] for x in due if x["counts"] < 0)
    return {"now": now, "income": income, "costs": costs, "free": now + income - costs}
