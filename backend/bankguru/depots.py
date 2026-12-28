"""Depots that are filled from broker files, and the course of wealth over time.

A file tells what was bought and sold, not what it is worth today. The value is therefore the number
of shares times the last known price: from the latest trade or as entered by the user.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .db import placeholders
from .ingest import cents


@dataclass
class Trade:
    key: str  # recognises the same trade in the next file
    date: str
    isin: str
    name: str
    shares: Decimal  # negative = out
    price: Decimal | None
    amount: int = 0  # cents including fees and taxes, negative = paid


@dataclass
class Position:
    name: str = ""
    shares: Decimal = Decimal(0)
    cost: Decimal = Decimal(0)  # cents


def store(conn, account_id: int, trades: list[Trade], import_id: int | None) -> int:
    before = conn.total_changes
    conn.executemany(
        """INSERT OR IGNORE INTO trades (account_id, import_id, key, date, isin, name, shares, price, amount)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                account_id,
                import_id,
                t.key,
                t.date,
                t.isin,
                t.name,
                str(t.shares),
                None if t.price is None else str(t.price),
                t.amount,
            )
            for t in trades
        ],
    )
    return conn.total_changes - before


def set_holdings(conn, account_id: int, holdings: list) -> None:
    """What the bank says is in the depot right now."""
    conn.execute("DELETE FROM holdings WHERE account_id = ?", (account_id,))
    conn.executemany(
        """INSERT OR REPLACE INTO holdings (account_id, isin, name, quantity, value, as_of, cost)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [(account_id, h.isin, h.name, h.quantity, h.value, h.as_of, h.cost) for h in holdings],
    )
    if _trades(conn, account_id):  # the course over time uses them, too
        conn.executemany(
            "INSERT OR REPLACE INTO prices (account_id, isin, date, price) VALUES (?, ?, ?, ?)",
            [
                (account_id, h.isin, h.as_of, str(Decimal(h.value) / 100 / Decimal(h.quantity)))
                for h in holdings
                if h.as_of and Decimal(h.quantity) > 0
            ],
        )


def fetched(conn, account_id: int) -> bool:
    return bool(conn.execute("SELECT 1 FROM bank_accounts WHERE account_id = ?", (account_id,)).fetchone())


def positions(trades: list) -> dict[str, Position]:
    """Average cost: selling half of the shares takes away half of what they cost."""
    result: dict[str, Position] = defaultdict(Position)
    # Splits book the old shares out and the new ones in; look at them as one step.
    steps: dict[tuple, list] = {}
    for number, t in enumerate(sorted(trades, key=lambda t: t["date"])):
        free = t["amount"] == 0 and not t["price"]
        steps.setdefault((t["date"], t["isin"]) if free else (number,), []).append(t)
    for step in steps.values():
        p = result[step[0]["isin"]]
        p.name = step[-1]["name"] or p.name
        change = sum(Decimal(t["shares"]) for t in step)
        paid = sum(-t["amount"] for t in step)
        if change < 0:
            p.cost = p.cost * (p.shares + change) / p.shares if p.shares + change > 0 else Decimal(0)
        else:
            p.cost += paid
        p.shares += change
    return result


def _prices(conn, account_id: int, trades: list) -> dict[str, list[tuple[str, Decimal]]]:
    found: dict[str, dict[str, Decimal]] = defaultdict(dict)
    for t in sorted(trades, key=lambda t: t["date"]):
        if t["price"]:
            found[t["isin"]][t["date"]] = Decimal(t["price"])
    for r in conn.execute("SELECT * FROM prices WHERE account_id = ?", (account_id,)):
        found[r["isin"]][r["date"]] = Decimal(r["price"])
    return {isin: sorted(days.items()) for isin, days in found.items()}


def _at(points: list[tuple[str, object]], day: str):
    """The last value up to this day, or the first one ever known."""
    if not points:
        return None
    return points[max(0, bisect_right([p[0] for p in points], day) - 1)][1]


def _trades(conn, account_id: int) -> list:
    return conn.execute("SELECT * FROM trades WHERE account_id = ? ORDER BY date, id", (account_id,)).fetchall()


def cash(conn, account_id: int, trades: list, day: str = "9999") -> int:
    """Money lying in the depot. Only known when the file also brings deposits and dividends."""
    booked = conn.execute(
        "SELECT sum(amount) FROM transactions WHERE account_id = ? AND deleted = 0"
        " AND flow != 'opening' AND date <= ?",
        (account_id, day),
    ).fetchone()[0]
    return max(0, (booked or 0) + sum(t["amount"] for t in trades if t["date"] <= day)) if booked else 0


def incomplete(conn, account_id: int) -> bool:
    """More sold than bought: the file does not reach back to the beginning."""
    return any(p.shares < 0 for p in positions(_trades(conn, account_id)).values())


def rebuild(conn, account_id: int) -> None:
    """Holdings and balance follow from the trades, unless the bank tells them."""
    if fetched(conn, account_id):
        return
    trades = _trades(conn, account_id)
    conn.execute("DELETE FROM holdings WHERE account_id = ?", (account_id,))
    if not trades:
        conn.execute("UPDATE accounts SET balance = NULL, balance_at = NULL WHERE id = ?", (account_id,))
        return
    prices, total, newest = _prices(conn, account_id, trades), 0, max(t["date"] for t in trades)
    for isin, p in positions(trades).items():
        if p.shares <= 0:
            continue
        points = prices.get(isin)
        value = cents(points[-1][1] * p.shares) if points else round(p.cost)
        as_of = points[-1][0] if points else None
        newest = max(newest, as_of or newest)
        total += value
        conn.execute(
            """INSERT INTO holdings (account_id, isin, name, quantity, value, as_of, cost)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (account_id, isin, p.name or isin, str(p.shares), value, as_of, round(p.cost)),
        )
    conn.execute(
        "UPDATE accounts SET balance = ?, balance_at = ?, balance_import_id = NULL WHERE id = ?",
        (total + cash(conn, account_id, trades), newest, account_id),
    )


# --- wealth --------------------------------------------------------------------------------


def _depot_value(conn, account, trades: list, days: list[str]) -> list[int]:
    told = [
        tuple(p)
        for p in conn.execute(
            "SELECT date, balance FROM balance_history WHERE account_id = ? ORDER BY date", (account["id"],)
        )
    ]
    if not trades:
        if told:
            return [_at(told, day) for day in days]
        return _account_value(conn, account, days)
    prices, fed, result = _prices(conn, account["id"], trades), fetched(conn, account["id"]), []
    for day in days:
        if told and fed and told[0][0] <= day:  # from then on the bank knows better than the files
            result.append(_at(told, day))
            continue
        held = positions([t for t in trades if t["date"] <= day])
        value = sum(
            cents(_at(prices[isin], day) * p.shares) if isin in prices else round(p.cost)
            for isin, p in held.items()
            if p.shares > 0
        )
        result.append(value + cash(conn, account["id"], trades, day))
    return result


def _account_value(conn, account, days: list[str]) -> list[int]:
    """Counts back from today's balance. Before the first booking nothing is known, so it stays level."""
    rows = conn.execute(
        """SELECT date, amount, flow FROM transactions WHERE account_id = ? AND deleted = 0
           AND (? IS NULL OR date <= ?) ORDER BY date, flow != 'opening'""",
        (account["id"], account["balance_at"], account["balance_at"]),
    ).fetchall()
    total = sum(r["amount"] for r in rows)
    start = 0 if account["balance"] is None else account["balance"] - total
    opening = sum(r["amount"] for r in rows if r["flow"] == "opening")
    result, position, value = [], 0, start
    for day in days:
        while position < len(rows) and rows[position]["date"] <= day:
            value += rows[position]["amount"]
            position += 1
        result.append(value if position else start + opening)
    return result


def wealth(conn, spaces: list[int], months: int | None = 24, today: date | None = None) -> dict:
    """Month ends and today: what was on all accounts and what the depots were worth."""
    today = today or date.today()
    accounts = conn.execute(
        f"SELECT * FROM accounts WHERE space_id IN ({placeholders(spaces)})", spaces
    ).fetchall()
    trades = {a["id"]: _trades(conn, a["id"]) for a in accounts if a["kind"] == "depot"}
    first = conn.execute(
        f"""SELECT min(day) FROM (
              SELECT min(t.date) AS day FROM transactions t JOIN accounts a ON a.id = t.account_id
                WHERE t.deleted = 0 AND a.space_id IN ({placeholders(spaces)})
              UNION ALL SELECT min(t.date) FROM trades t JOIN accounts a ON a.id = t.account_id
                WHERE a.space_id IN ({placeholders(spaces)}))""",
        (*spaces, *spaces),
    ).fetchone()[0] or str(today)
    days, day = [today], today.replace(day=1) - timedelta(days=1)
    while str(day) >= first and (months is None or len(days) <= months):
        days.append(day)
        day = day.replace(day=1) - timedelta(days=1)
    shown = [str(d) for d in reversed(days)]
    sums = {"accounts": [0] * len(shown), "depots": [0] * len(shown)}
    for a in accounts:
        depot = a["kind"] == "depot"
        values = _depot_value(conn, a, trades[a["id"]], shown) if depot else _account_value(conn, a, shown)
        side = sums["depots" if depot else "accounts"]
        for i, v in enumerate(values):
            side[i] += v
    return {
        "points": [
            {"date": d, "accounts": a, "depots": b, "total": a + b}
            for d, a, b in zip(shown, sums["accounts"], sums["depots"])
        ]
    }
