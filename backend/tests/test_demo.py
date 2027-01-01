"""The demo has to show something on every day: somebody may look at it on the first of a month."""

from datetime import date

import pytest

from moneander import demo
from moneander.categorize import engine


@pytest.mark.parametrize("today", ["2027-01-01", "2027-01-15", "2027-03-01", "2027-03-31", "2028-02-29"])
def test_something_to_sort(conn, today):
    demo.fill(date.fromisoformat(today))
    found = conn.execute(f"""SELECT t.date, t.payee FROM transactions t JOIN accounts a ON a.id = t.account_id
                             WHERE a.name = 'DKB' AND {engine.needs_review_sql()}""").fetchall()
    assert any("marktstand" in t["payee"].lower() for t in found)
    assert conn.execute("SELECT max(date) FROM transactions").fetchone()[0] <= today
    # The toys from the private card, for the family
    shared = "SELECT count(*) FROM shares s JOIN transactions t ON t.id = s.transaction_id WHERE t.payee LIKE 'Spielwaren%'"
    assert conn.execute(shared).fetchone()[0] == 1
