"""Where the money came from and where it went, month by month.

Money moved between own accounts is not spending. Two exceptions keep the picture honest:
moving it to savings or a depot counts as saved, and moving it to a space that is not part of the
view (say, from the private to the family account) shows up as such.

A single booking can be shared with another space. For the statistics that is the same as if the
person had moved the money there first and then spent it from the other space.

What belongs to a holiday or project is an entry of its own instead of its categories. It stays out
of the comparison with a normal month and out of the limits, so that both keep their meaning.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median

from . import tags
from .db import placeholders
from .texts import tr

# A shared booking is only visible in the other space while it is an ordinary, existing one.
SHARED = "t.deleted = 0 AND t.flow = 'normal'"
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
    tag: int | None = None  # the holiday or project whose name this is

    @property
    def group(self) -> tuple[str, str, int | None]:
        return self.kind, self.name, self.tag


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
               c.kind, shown_name(c.key, c.name) AS name, ta.kind AS target_kind, ta.space_id AS target_space,
               s.id AS split, s.amount AS part, sc.kind AS part_kind, shown_name(sc.key, sc.name) AS part_name,
               sh.space_id AS given_to
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN shares sh ON sh.transaction_id = t.id AND t.flow = 'normal'
              AND sh.space_id NOT IN ({placeholders(spaces)})
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN accounts ta ON ta.id = t.transfer_account_id
            LEFT JOIN splits s ON s.transaction_id = t.id AND t.flow = 'normal' AND sh.space_id IS NULL
            LEFT JOIN categories sc ON sc.id = s.category_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND a.in_stats = 1 AND t.deleted = 0
              AND t.flow != 'opening' AND t.date >= ? AND t.date < ?
            ORDER BY t.date DESC, t.id DESC""",
        (*spaces, *spaces, f"{first}-01", f"{shift(last, 1)}-01"),
    )
    result = []
    trips = tags.separate_names(conn, spaces)

    def spent(tx_id: int, month: str, kind: str | None, name: str | None, amount: int) -> Line:
        return on_trip(_decided(tx_id, month, kind, name, amount))

    def on_trip(line: Line) -> Line:
        if line.tx_id in trips and line.kind != "saving":
            # Money coming back, say from friends who pay their share, lowers the cost.
            line.kind, (line.tag, line.name) = "expense", trips[line.tx_id]
        return line

    for r in rows:
        if r["given_to"]:
            result.append(on_trip(Line(r["id"], r["month"], *_moved(r["amount"]), r["amount"])))
            continue
        if r["flow"] == "transfer":
            if r["target_space"] is None or r["account_kind"] not in SPENDING_KINDS:
                continue
            if r["target_space"] not in spaces:
                kind, name = _moved(r["amount"])
            elif r["target_kind"] in ("savings", "depot"):
                kind, name = "saving", tr(SAVING)
            else:
                continue
            result.append(Line(r["id"], r["month"], kind, name, r["amount"]))
            continue
        amount, kind, name = r["amount"], r["kind"], r["name"]
        if r["split"]:
            amount, kind, name = r["part"], r["part_kind"], r["part_name"]
        result.append(spent(r["id"], r["month"], kind, name, amount))
    for r in conn.execute(
        f"""SELECT t.id, substr(t.date, 1, 7) AS month, t.amount, c.kind, shown_name(c.key, c.name) AS name {_shared_rows(spaces)}
              AND t.date >= ? AND t.date < ? ORDER BY t.date DESC, t.id DESC""",
        (*spaces, *spaces, f"{first}-01", f"{shift(last, 1)}-01"),
    ):
        result.append(spent(r["id"], r["month"], r["kind"], r["name"], r["amount"]))
        result.append(Line(r["id"], r["month"], *_moved(-r["amount"]), -r["amount"]))
    return result


def _shared_rows(spaces: list[int]) -> str:
    """Bookings shared with these spaces from outside; takes the spaces twice as arguments."""
    marks = placeholders(spaces)
    return f"""FROM shares sh JOIN transactions t ON t.id = sh.transaction_id
        JOIN accounts a ON a.id = t.account_id LEFT JOIN categories c ON c.id = sh.category_id
        WHERE sh.space_id IN ({marks}) AND a.space_id NOT IN ({marks}) AND {SHARED}"""


def _moved(amount: int) -> tuple[str, str]:
    return ("expense", tr(TO_OTHER)) if amount < 0 else ("income", tr(FROM_OTHER))


def _decided(tx_id: int, month: str, kind: str | None, name: str | None, amount: int) -> Line:
    if kind:
        return Line(tx_id, month, kind, name, amount)
    return Line(
        tx_id, month, *(("income", tr(OPEN_INCOME)) if amount > 0 else ("expense", tr(OPEN))), amount, False
    )


def _totals(found: list[Line]) -> dict[str, dict[tuple[str, str, int | None], int]]:
    """month -> (side, name, tag) -> amount as shown, always positive.

    A refund lowers its category. Only what is positive after the whole month counts as income.
    """
    sums: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for line in found:
        sums[line.month][line.group] += line.amount
    result: dict[str, dict] = {}
    for month, groups in sums.items():
        shown = result.setdefault(month, {})
        for (kind, name, tag), amount in groups.items():
            side = "saving" if kind == "saving" else "income" if amount > 0 else "expense"
            # An income and an expense category may have the same name and end up on the same side.
            key = side, name, tag
            shown[key] = shown.get(key, 0) + (amount if side == "income" else -amount)
    return result


def full_months(conn, spaces: list[int], month: str) -> list[str]:
    """Up to six months before this one that are completely covered by bookings."""
    if not spaces:
        return []
    first, _ = _covered(conn, spaces, "AND a.in_stats = 1")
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
        for (kind, name, tag), amount in now.items():
            if kind != wanted or amount == 0:
                continue
            normal = None
            if len(before) >= 2 and tag is None:
                normal = round(median(totals.get(m, {}).get((kind, name, None), 0) for m in before))
            groups.append(
                {
                    "name": name,
                    "amount": amount,
                    "normal": normal,
                    # Small sums always jump around, so the difference must also be worth a look.
                    "above": kind == "expense"
                    and name != tr(OPEN)
                    and normal is not None
                    and amount > max(normal * 1.25, normal + 2000),
                    "open": name == tr(OPEN) and tag is None,
                    "tag": tag,
                }
            )
        return sorted(groups, key=lambda g: -g["amount"])

    income, expense, saving = side("income"), side("expense"), side("saving")
    earned, spent, saved = (sum(g["amount"] for g in groups) for groups in (income, expense, saving))
    normal_spent = None
    if len(before) >= 2:
        normal_spent = round(
            median(
                sum(a for (k, _, tag), a in totals.get(m, {}).items() if k == "expense" and tag is None)
                for m in before
            )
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


def group_lines(conn, spaces: list[int], month: str, side: str, name: str, tag: int | None = None) -> list[Line]:
    """The bookings behind one entry of the overview; they add up to the amount shown there."""
    found = [line for line in lines(conn, spaces, month, month) if line.name == name and line.tag == tag]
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
    first, last = _covered(conn, spaces)
    return (first or today)[:7], max((last or today)[:7], today)


def _covered(conn, spaces: list[int], more: str = "") -> tuple[str | None, str | None]:
    """First and last booking day; shared bookings count only where a space has none of its own."""
    first, last = conn.execute(
        f"""SELECT min(t.date), max(t.date) FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE a.space_id IN ({placeholders(spaces)}) AND t.deleted = 0 AND t.flow != 'opening' {more}""",
        spaces,
    ).fetchone()
    if first:
        return first, last
    return tuple(
        conn.execute(f"SELECT min(t.date), max(t.date) {_shared_rows(spaces)}", (*spaces, *spaces)).fetchone()
    )


def limits(conn, spaces: list[int], month: str) -> list[dict]:
    """How much of each monthly limit is used. A limit belongs to one space and counts only there."""
    result = []
    for space in spaces:
        wanted = conn.execute(
            """SELECT NULL AS id, NULL AS name, month_limit FROM spaces WHERE id = ? AND month_limit IS NOT NULL
               UNION ALL SELECT id, shown_name(key, name), month_limit FROM categories
               WHERE space_id = ? AND month_limit IS NOT NULL AND kind = 'expense'""",
            (space, space),
        ).fetchall()
        if not wanted:
            continue
        spent = {
            n: a
            for (kind, n, tag), a in _totals(lines(conn, [space], month, month)).get(month, {}).items()
            if kind == "expense" and tag is None
        }
        for w in wanted:
            used = sum(spent.values()) if w["id"] is None else spent.get(w["name"], 0)
            result.append(
                {
                    "space_id": space,
                    "category_id": w["id"],
                    "name": w["name"],
                    "limit": w["month_limit"],
                    "spent": used,
                }
            )
    return sorted(result, key=lambda x: (x["category_id"] is not None, -x["spent"] / x["limit"]))
