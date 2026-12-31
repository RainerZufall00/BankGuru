"""What is still to come this month, when a contract has to be cancelled, and banks that stopped delivering."""

from datetime import UTC, date, datetime, timedelta

import pytest
from test_api import account, anna, ben, book, space  # noqa: F401

from moneander import contracts, stats
from moneander.banking import service
from moneander.ingest import Booking, ingest


class Day(date):
    """Monday, 14 December 2026"""

    @classmethod
    def today(cls):
        return cls(2026, 12, 14)


@pytest.fixture
def giro(world, monkeypatch):
    monkeypatch.setattr(contracts, "date", Day)
    monkeypatch.setattr(stats, "date", Day)
    acc = world.account(world.anna_space)
    put(world, acc, "2026-12-13", -100, "Heute irgendwas")
    return acc


def put(world, acc, day, cents, payee):
    ingest(world.conn, acc, [Booking(day, cents, payee)], "test")


def monthly(world, acc, day, cents, payee, first=6, last=11):
    for m in range(first, last + 1):
        put(world, acc, f"2026-{m:02}-{day:02}", cents, payee)


def coming(world, *spaces, known=None):
    chosen = list(spaces or [world.anna_space])
    return contracts.coming(world.conn, chosen, contracts.find(world.conn, chosen), known or chosen)


def forecast(world, *spaces):
    chosen = list(spaces or [world.anna_space])
    return contracts.forecast(stats.overview(world.conn, chosen, "2026-12"), coming(world, *chosen))


def choose(world, payee, **fields):
    c = next(c for c in contracts.find(world.conn, [world.anna_space]) if c.last["payee"] == payee)
    world.conn.execute(
        f"INSERT OR REPLACE INTO contract_choices (transaction_id, {','.join(fields)}) VALUES (?{',?' * len(fields)})",
        (c.last["id"], *fields.values()),
    )
    contracts.spread(world.conn, [world.anna_space])


def test_free_until_the_end_of_the_month(world, giro):
    monthly(world, giro, 28, 300000, "Nordlicht GmbH")
    monthly(world, giro, 20, -5000, "Telekom")
    monthly(world, giro, 2, -90000, "Hausverwaltung Klein", last=12)  # already paid
    due = coming(world)
    assert [(c["name"], c["next"], c["counts"]) for c in due] == [
        ("Telekom", "2026-12-20", -5000), ("Nordlicht GmbH", "2026-12-28", 300000),
    ]  # fmt: skip
    now = -90100
    assert forecast(world) == {"now": now, "income": 300000, "costs": 5000, "free": now + 295000}
    # An account that does not count in the overview changes nothing there.
    world.conn.execute("UPDATE accounts SET in_stats = 0")
    assert coming(world) == [] and forecast(world) is None


def test_overdue_and_not_fetched(world, giro):
    monthly(world, giro, 10, -5000, "Telekom")
    monthly(world, giro, 5, -2000, "Netflix")
    # 10 December may still come; 5 December did not, although there are newer bookings.
    assert [c["name"] for c in coming(world)] == ["Telekom"]
    # Nothing was fetched since November: both are still missing in this month.
    world.conn.execute("DELETE FROM transactions WHERE date > '2026-11-30'")
    assert [(c["name"], c["next"]) for c in coming(world)] == [
        ("Netflix", "2026-12-05"),
        ("Telekom", "2026-12-10"),
    ]


def test_payment_from_the_end_of_last_month(world, giro, monkeypatch):
    monkeypatch.setattr(Day, "today", classmethod(lambda cls: cls(2026, 12, 2)))
    world.conn.execute("DELETE FROM transactions")
    monthly(world, giro, 30, -90000, "Hausverwaltung Klein", last=10)
    put(world, giro, "2026-12-01", -100, "Heute irgendwas")
    # The one of November is late, and so it counts in December like the next one.
    assert [c["next"] for c in coming(world)] == ["2026-11-30", "2026-12-30"]


def test_spread_costs_count_with_their_part(world, giro):
    for year in (2024, 2025):
        put(world, giro, f"{year}-12-20", -60000, "HUK-COBURG")
    choose(world, "Huk-coburg", months=12, spread=1)
    (c,) = coming(world)
    assert (c["amount"], c["counts"]) == (-60000, -5000)
    assert forecast(world)["costs"] == 5000
    free = forecast(world)["free"]
    # Once it is booked, the month shows what the forecast said.
    put(world, giro, "2026-12-20", -60000, "HUK-COBURG")
    contracts.spread(world.conn, [world.anna_space])
    assert -stats.overview(world.conn, [world.anna_space], "2026-12")["from_balance"] == free


def transfer(world, source, target, day, cents):
    for acc, other, amount in ((source, target, -cents), (target, source, cents)):
        world.conn.execute(
            """INSERT INTO transactions (account_id, date, amount, payee, raw_payee, purpose, source, flow, transfer_account_id)
               VALUES (?, ?, ?, 'Anna', 'Anna', '', 'test', 'transfer', ?)""",
            (acc, day, amount, other),
        )


def test_standing_orders(world, giro):
    save = world.account(world.anna_space, "Tagesgeld", "savings")
    house = world.account(world.family, "Haushaltskonto")
    for m in range(7, 12):
        transfer(world, giro, save, f"2026-{m:02}-20", 20000)
        transfer(world, giro, house, f"2026-{m:02}-25", 60000)
    transfer(world, giro, save, "2026-11-03", 900000)  # once is not regularly
    due = coming(world, known=[world.anna_space, world.family])
    assert [(c["name"], c["counts"], c["transfer"]) for c in due] == [
        ("Tagesgeld", -20000, True), ("Haushaltskonto", -60000, True),
    ]  # fmt: skip
    # Within the view, money for the household only changes the account.
    assert [c["name"] for c in coming(world, world.anna_space, world.family)] == ["Tagesgeld"]
    # Seen from the family it comes in; whose account it is remains private for others.
    (c,) = coming(world, world.family, known=[world.ben_space, world.family])
    assert (c["name"], c["counts"]) == ("Anderer Bereich", 60000)


# --- terms --------------------------------------------------------------------------------


def term(today, **more):
    choice = {
        "term_until": "2026-12-31",
        "renews": 12,
        "notice": 3,
        "notice_unit": "months",
        "cancelled": None,
        "kept": None,
    }
    return contracts.term(choice | more, date.fromisoformat(today))


@pytest.mark.parametrize(
    ("today", "fields", "end", "deadline", "remind"),
    [
        ("2026-08-01", {}, "2026-12-31", "2026-09-30", False),
        ("2026-08-31", {}, "2026-12-31", "2026-09-30", True),
        ("2026-09-30", {}, "2026-12-31", "2026-09-30", True),
        ("2026-10-01", {}, "2027-12-31", "2027-09-30", False),  # too late: one more year
        ("2027-09-15", {}, "2027-12-31", "2027-09-30", True),
        ("2026-09-15", {"kept": "2026-12-31"}, "2026-12-31", "2026-09-30", False),
        ("2027-09-15", {"kept": "2026-12-31"}, "2027-12-31", "2027-09-30", True),  # asked again a year later
        ("2026-12-10", {"notice": 2, "notice_unit": "weeks"}, "2026-12-31", "2026-12-17", True),
        ("2026-12-10", {"notice": 10, "notice_unit": "days"}, "2026-12-31", "2026-12-21", True),
        ("2026-11-20", {"renews": 1, "notice": 1}, "2026-12-31", "2026-11-30", True),
        ("2027-03-20", {"renews": 1, "notice": 1}, "2027-04-30", "2027-03-30", False),  # can be left every month
        ("2026-09-15", {"renews": 0}, "2026-12-31", None, False),
        ("2026-09-15", {"cancelled": "2026-12-31"}, "2026-12-31", None, False),
        ("2028-01-05", {"cancelled": "2026-12-31"}, "2026-12-31", None, False),
    ],
)
def test_term(today, fields, end, deadline, remind):
    t = term(today, **fields)
    assert (t["end"], t["deadline"], t["remind"]) == (end, deadline, remind)


def test_term_with_the_last_day_of_february():
    t = term("2027-01-10", term_until="2027-02-28", notice=1)
    assert (t["end"], t["deadline"]) == ("2027-02-28", "2027-01-28")


def test_cancelled_contract_stops_the_forecast(world, giro):
    monthly(world, giro, 20, -5000, "Telekom")
    ends = {"term_until": "2026-12-19", "renews": 12, "notice": 1, "notice_unit": "months"}
    choose(world, "Telekom", **ends)
    assert [c["next"] for c in coming(world)] == ["2026-12-20"]
    choose(world, "Telekom", **ends, cancelled="2026-12-19")
    assert coming(world) == []
    (c,) = contracts.listing(world.conn, [world.anna_space])
    assert c["next"] is None and c["term"]["cancelled"] and not c["ended"]


def back(months, day=1):
    return str(contracts.add_months(date.today().replace(day=1), -months, day))


def test_answer_a_reminder(anna):  # noqa: F811
    giro_ = account(anna)
    for n in range(1, 6):
        book(anna, giro_, back(n), -19.99, "Mobilfunk Nord")
    (c,) = anna.ok("GET", "/contracts")
    assert c["term"] is None
    until = str(date.today() + timedelta(days=40))
    told = {"until": until, "renews": 12, "notice": 4, "unit": "weeks"}
    body = {"name": "Handy", "months": 1}

    def change(**fields):
        anna.ok("PUT", f"/contracts/{c['id']}", json=body | fields)
        return anna.ok("GET", "/contracts")[0]["term"]

    def soon():
        return [(d["name"], d["end"]) for d in anna.ok("GET", "/overview")["deadlines"]]

    now = change(term=told)
    assert (
        now["remind"]
        and now["deadline"] == str(date.today() + timedelta(days=12))
        and soon() == [("Handy", until)]
    )
    assert change(name="Handy") == now  # something else changes, the term stays
    anna.ok("POST", f"/contracts/{c['id']}/decision", json={"cancelled": False})
    assert soon() == [] and change()["remind"] is False
    assert change(term=told)["remind"] is False  # saved again without a change
    assert change(term=told | {"notice": 5})["remind"]  # other terms, asked again
    anna.ok("POST", f"/contracts/{c['id']}/decision", json={"cancelled": True})
    now = anna.ok("GET", "/contracts")[0]["term"]
    assert soon() == [] and now["cancelled"] and now["end"] == until
    assert change(term=told | {"notice": 5, "cancelled": False})["cancelled"] is False
    assert change(term=told | {"cancelled": True})["end"] == until
    assert change(term=None) is None
    anna.fails("POST", f"/contracts/{c['id']}/decision", 400, json={"cancelled": True})
    anna.fails("PUT", f"/contracts/{c['id']}", 422, json=body | {"term": told | {"renews": 5}})
    anna.fails("PUT", f"/contracts/{c['id']}", 422, json=body | {"term": told | {"until": "0001-01-01"}})


# --- banks --------------------------------------------------------------------------------


def ago(days):
    return (datetime.now(UTC) - timedelta(days=days, minutes=5)).isoformat(timespec="seconds")


def ahead(days):
    return f"{date.today() + timedelta(days=days)}T00:00:00Z"


@pytest.mark.parametrize(
    ("fields", "kind", "found"),
    [
        ({"auto": 1, "last_sync": ago(3), "last_error": "x"}, "giro", ("failing", 3)),
        ({"auto": 1, "last_sync": ago(0), "last_error": "x"}, "giro", None),  # may work again soon
        ({"auto": 1, "last_sync": ago(30)}, "giro", None),  # the server was off
        ({"auto": 0, "last_sync": ago(20)}, "giro", ("forgotten", 20)),
        ({"auto": 0, "last_sync": ago(20)}, "depot", None),
        ({"auto": 0, "last_sync": ago(5), "last_error": "Der Abruf wurde abgebrochen."}, "giro", None),
        ({"auto": 1, "last_sync": ago(0), "valid_until": ahead(9)}, "giro", ("expiring", 9)),
        ({"auto": 1, "last_sync": ago(4), "last_error": "x", "valid_until": ahead(-3)}, "depot", ("expired", 3)),
        ({"auto": 1, "last_sync": ago(0), "valid_until": ahead(90)}, "giro", None),
    ],
)
def test_banks_that_need_the_user(world, fields, kind, found):
    fields = {"user_id": world.anna, "provider": "enablebanking", "name": "DKB"} | fields
    cid = world.conn.execute(
        f"INSERT INTO connections ({','.join(fields)}) VALUES ({','.join('?' * len(fields))})", (*fields.values(),)
    ).lastrowid
    acc = world.account(world.anna_space, kind=kind)
    assert service.problems(world.conn, world.anna) == []  # not in use yet
    world.conn.execute(
        "INSERT INTO bank_accounts (connection_id, external_id, name, kind, account_id) VALUES (?, 'x', 'x', ?, ?)",
        (cid, kind, acc),
    )
    got = [(p["kind"], p["days"]) for p in service.problems(world.conn, world.anna)]
    assert got == ([found] if found else [])
    assert service.problems(world.conn, world.ben) == []
    world.conn.execute("UPDATE accounts SET closed = 1")
    assert service.problems(world.conn, world.anna) == []
