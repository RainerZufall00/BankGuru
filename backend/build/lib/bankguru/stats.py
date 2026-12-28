"""Where the money came from and where it went, month by month.

Money moved between own accounts is not spending. Two exceptions keep the picture honest:
moving it to savings or a depot counts as saved, and moving it to a space that is not part of the
view (say, from the private to the family account) shows up as such.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median

from .db import placeholders

SPENDING_KINDS = ("giro", "card", "cash")
OPEN = "Noch offen"
OPEN_INCOME = "Sonstige Eingänge"
SAVING = "Sparen & Anlegen"
TO_OTHER, FROM_OTHER = "Übertrag in anderen Bereich", "Übertrag aus anderem Bereich"
NORMAL_MONTHS = 6


@dataclass
class Line:
    tx_id: int
    month: str
    kind: str  # expense | income | saving
    name: str
    amount: int  # as booked: negative = money out
    known: bool = True  # False = nobody has decided on a category yet


def shift(month: str, by: int) -> str:
    y, m = map(int, month.split("-"))
    y, m = divmod(y * 12 + m - 1 + by, 12)
    return f"{y:04}-{m + 1:02}"


def lines(conn, spaces: list[int], first: str, last: str) -> list[Line]:
    """Everything that counts between two months (inclusive), split bookings as their parts."""
    if not spaces:
        return []
    rows = conn.execute(
        f"""SELECT t.id, substr(t.date, 1, 7) AS month, t.amount, t.flow, a.kind AS account_kind,
               c.kind, c.name, ta.kind AS target_kind, ta.space_id AS target_space,
               s.id AS split, s.amount AS part, sc.kind AS part_kind, sc.name AS part_name
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN accounts ta ON ta.id = t.transfer_account_id
            LEFT JOIN splits s ON s.transaction_id = t.id AND t.flow = 'normal'
            LEFT JOIN categories sc ON sc.id = s.category_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND a.in_stats = 1 AND t.deleted = 0
              AND t.flow != 'opening' AND t.date >= ? AND t.date < ?
            ORDER BY t.date DESC, t.id DESC""",
        (*spaces, f"{first}-01", f"{shift(last, 1)}-01"),
    )
    result = []
    for r in rows:
        if r["flow"] == "transfer":
            if r["target_space"] is None or r["account_kind"] not in SPENDING_KINDS:
                continue
            if r["target_space"] not in spaces:
                kind, name = ("expense", TO_OTHER) if r["amount"] < 0 else ("income", FROM_OTHER)
            elif r["target_kind"] in ("savings", "depot"):
                kind, name = "saving", SAVING
            else:
                continue
            result.append(Line(r["id"], r["month"], kind, name, r["amount"]))
            continue
        amount, kind, name = r["amount"], r["kind"], r["name"]
        if r["split"]:
            amount, kind, name = r["part"], r["part_kind"], r["part_name"]
        if kind:
            result.append(Line(r["id"], r["month"], kind, name, amount))
        else:
            income = amount > 0
            result.append(
                Line(
                    r["id"], r["month"], *(("income", OPEN_INCOME) if income else ("expense", OPEN)), amount, False
                )
            )
    return result


def _totals(found: list[Line]) -> dict[str, dict[tuple[str, str], int]]:
    """month -> (side, name) -> amount as shown, always positive.

    A refund lowers its category. Only what is positive after the whole month counts as income.
    """
    sums: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for line in found:
        sums[line.month][line.kind, line.name] += line.amount
    result: dict[str, dict] = {}
    for month, groups in sums.items():
        shown = result.setdefault(month, {})
        for (kind, name), amount in groups.items():
            if kind == "saving":
                shown["saving", name] = -amount
            elif amount > 0:
                shown["income", name] = amount
            elif amount < 0:
                shown["expense", name] = -amount
    return result


def full_months(conn, spaces: list[int], month: str) -> list[str]:
    """Up to six months before this one that are completely covered by bookings."""
    if not spaces:
        return []
    first = conn.execute(
        f"""SELECT min(t.date) FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND a.in_stats = 1 AND t.deleted = 0
              AND t.flow != 'opening'""",
        spaces,
    ).fetchone()[0]
    months = [shift(month, -n) for n in range(NORMAL_MONTHS, 0, -1)]
    # The account's first booking rarely falls on the 1st; a few days late still counts as full.
    return [m for m in months if first and first <= f"{m}-05" and m < str(date.today())[:7]]


def overview(conn, spaces: list[int], month: str) -> dict:
    found = lines(conn, spaces, shift(month, -NORMAL_MONTHS), month)
    totals = _totals(found)
    now = totals.get(month, {})
    before = full_months(conn, spaces, month)

    def side(wanted: str) -> list[dict]:
        groups = []
        for (kind, name), amount in now.items():
            if kind != wanted or amount == 0:
                continue
            normal = None
            if len(before) >= 2:
                normal = round(median(totals.get(m, {}).get((kind, name), 0) for m in before))
            groups.append(
                {
                    "name": name,
                    "amount": amount,
                    "normal": normal,
                    # Small sums always jump around, so the difference must also be worth a look.
                    "above": kind == "expense"
                    and name != OPEN
                    and normal is not None
                    and amount > max(normal * 1.25, normal + 2000),
                    "open": name == OPEN,
                }
            )
        return sorted(groups, key=lambda g: -g["amount"])

    income, expense, saving = side("income"), side("expense"), side("saving")
    earned, spent, saved = (sum(g["amount"] for g in groups) for groups in (income, expense, saving))
    normal_spent = None
    if len(before) >= 2:
        normal_spent = round(
            median(sum(a for (k, _), a in totals.get(m, {}).items() if k == "expense") for m in before)
        )
    return {
        "month": month,
        "income": income,
        "expense": expense,
        "saving": saving,
        "earned": earned,
        "spent": spent,
        "saved": saved,
        "left": earned - spent - saved,
        "normal_spent": normal_spent,
        "compared_months": len(before),
    }


def group_lines(conn, spaces: list[int], month: str, side: str, name: str) -> list[Line]:
    """The bookings behind one entry of the overview; they add up to the amount shown there."""
    found = [line for line in lines(conn, spaces, month, month) if line.name == name]
    if side == "saving":
        return [line for line in found if line.kind == "saving"]
    by_kind: dict[str, list[Line]] = defaultdict(list)
    for line in found:
        if line.kind != "saving":
            by_kind[line.kind].append(line)
    wanted_sign = 1 if side == "income" else -1
    return [line for part in by_kind.values() if sum(x.amount for x in part) * wanted_sign > 0 for line in part]


def month_range(conn, spaces: list[int]) -> tuple[str, str]:
    today = str(date.today())[:7]
    if not spaces:
        return today, today
    first, last = conn.execute(
        f"""SELECT min(t.date), max(t.date) FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND t.deleted = 0 AND t.flow != 'opening'""",
        spaces,
    ).fetchone()
    return (first or today)[:7], max((last or today)[:7], today)
