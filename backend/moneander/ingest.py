"""Takes bookings from any source into the database, each one only once."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import contracts
from .categorize import engine
from .categorize.text import clean_payee, words
from .db import tx


def is_day(text: str) -> bool:
    """A real day in a year that makes sense; some files fill gaps with 9999-12-31."""
    try:
        return len(text) == 10 and 1900 <= date.fromisoformat(text).year <= 2100
    except ValueError:
        return False


@dataclass
class Booking:
    date: str  # YYYY-MM-DD
    amount: int  # cents, negative = money out
    payee: str = ""
    purpose: str = ""
    counter_iban: str | None = None
    creditor_id: str | None = None
    booking_text: str | None = None

    def __post_init__(self):
        if not is_day(self.date):
            raise ValueError("not a day")
        self.payee = re.sub(r"\s+", " ", self.payee or "").strip()
        self.purpose = re.sub(r"\s+", " ", self.purpose or "").strip()
        self.counter_iban = tidy_iban(self.counter_iban)
        self.creditor_id = (self.creditor_id or "").strip() or None

    def key(self) -> str:
        parts = (self.date, str(self.amount), self.payee, self.purpose, self.counter_iban or "")
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


@dataclass
class Result:
    new: list[int] = field(default_factory=list)
    known: int = 0
    added: list[tuple[int, Booking]] = field(default_factory=list)  # the new ones with their ids
    unsure: int = 0  # taken over, but marked as a possible duplicate


def tidy_iban(value: str | None) -> str | None:
    value = re.sub(r"\s", "", value or "").upper()
    return value if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", value) else None


def cents(value) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), ROUND_HALF_UP))


def _likeness(booking: Booking, row) -> float | None:
    """How alike two texts are, 0..1; None when one side has no text to compare."""
    a = set(words(f"{booking.payee} {booking.purpose}"))
    b = set(words(f"{row['raw_payee'] or row['payee']} {row['payee']} {row['purpose']}"))
    if not a or not b:
        return None
    return len(a & b) / min(len(a), len(b))


def same_from_other_source(conn, account_id: int, source: str, b: Booking, taken: set[int]):
    """(row, sure) for a booking that another source has already brought."""
    day = date.fromisoformat(b.date)
    rows = conn.execute(
        """SELECT * FROM transactions t WHERE account_id = ? AND amount = ? AND date BETWEEN ? AND ?
           AND flow != 'opening' AND NOT EXISTS
             (SELECT 1 FROM tx_keys k WHERE k.transaction_id = t.id AND k.source = ?)""",
        (account_id, b.amount, str(day - timedelta(days=4)), str(day + timedelta(days=4)), source),
    ).fetchall()
    best = None
    for row in rows:
        if row["id"] in taken:
            continue
        apart = abs((date.fromisoformat(row["date"]) - day).days)
        like = _likeness(b, row)
        if b.counter_iban and row["counter_iban"]:
            like = 1.0 if b.counter_iban == row["counter_iban"] else 0.0
        rank = (0.5 if like is None else like, -apart)
        if best is None or rank > best[0]:
            best = (rank, row, like, apart)
    if best is None:
        return None, False
    _, row, like, apart = best
    if (like is None and apart <= 1) or (like or 0) > 0:
        return row, True
    return (row, False) if apart <= 1 else (None, False)


def ingest(conn, account_id: int, bookings: list[Booking], source: str, import_id: int | None = None) -> Result:
    result = Result()
    taken: set[int] = set()
    seen: Counter = Counter()
    stored: dict[str, int] = {}
    with tx(conn):
        for b in sorted(bookings, key=lambda b: b.date):
            # Two identical coffees on one day are two bookings: count instead of just looking.
            key = b.key()
            if key not in seen:
                stored[key] = conn.execute(
                    """SELECT count(*) FROM tx_keys k JOIN transactions t ON t.id = k.transaction_id
                       WHERE k.key = ? AND k.source = ? AND t.account_id = ?""",
                    (key, source, account_id),
                ).fetchone()[0]
            seen[key] += 1
            if seen[key] <= stored[key]:
                result.known += 1
                continue
            other, sure = same_from_other_source(conn, account_id, source, b, taken)
            if other is not None and sure:
                taken.add(other["id"])
                result.known += 1
                conn.execute("INSERT INTO tx_keys VALUES (?, ?, ?, ?)", (other["id"], source, key, import_id))
                conn.execute(
                    """UPDATE transactions SET counter_iban = coalesce(counter_iban, ?),
                       creditor_id = coalesce(creditor_id, ?), booking_text = coalesce(booking_text, ?),
                       purpose = CASE purpose WHEN '' THEN ? ELSE purpose END WHERE id = ?""",
                    (b.counter_iban, b.creditor_id, b.booking_text, b.purpose, other["id"]),
                )
                continue
            new = conn.execute(
                """INSERT INTO transactions (account_id, date, amount, payee, raw_payee, purpose, counter_iban,
                   creditor_id, booking_text, source, import_id, dup_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    account_id, b.date, b.amount, clean_payee(b.payee, b.purpose), b.payee, b.purpose,
                    b.counter_iban, b.creditor_id, b.booking_text, source, import_id,
                    other["id"] if other is not None else None,
                ),
            ).lastrowid  # fmt: skip
            result.unsure += other is not None
            conn.execute("INSERT INTO tx_keys VALUES (?, ?, ?, ?)", (new, source, key, import_id))
            result.new.append(new)
            result.added.append((new, b))
            taken.add(new)
        engine.categorize(conn, result.new)
        if result.new:
            space = conn.execute("SELECT space_id FROM accounts WHERE id = ?", (account_id,)).fetchone()[0]
            contracts.spread(conn, [space])
    return result


def set_balance(conn, account_id: int, balance: int, day: str, import_id: int | None = None) -> None:
    """Keeps the newest balance that the bank has told us."""
    conn.execute(
        """UPDATE accounts SET balance = ?, balance_at = ?, balance_import_id = ?
           WHERE id = ? AND (balance_at IS NULL OR balance_at <= ?)""",
        (balance, day, import_id, account_id, day),
    )
    conn.execute(
        "INSERT OR REPLACE INTO balance_history (account_id, date, balance, import_id) VALUES (?, ?, ?, ?)",
        (account_id, day, balance, import_id),
    )
