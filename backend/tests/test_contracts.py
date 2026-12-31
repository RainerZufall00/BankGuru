from datetime import date, timedelta

import pytest

from moneander import contracts
from moneander.ingest import Booking, ingest

TODAY = date.today()


def back(months, day=None):
    return str(contracts.add_months(TODAY.replace(day=min(TODAY.day, 28)), -months, day))


def book(conn, account, rows):
    ingest(conn, account, [Booking(*r) if isinstance(r, tuple) else r for r in rows], "test")


def found(conn, *spaces):
    return {c["name"]: c for c in contracts.listing(conn, list(spaces))}


@pytest.fixture
def giro(world):
    acc = world.account(world.anna_space)
    book(world.conn, acc, [(str(TODAY), -100, "Heute irgendwas")])
    return acc


def test_monthly_with_new_price(world, giro):
    book(world.conn, giro, [(back(n), -1299 if n > 2 else -1399, "Netflix") for n in range(1, 7)])
    c = found(world.conn, world.anna_space)["Netflix"]
    assert (c["months"], c["amount"], c["monthly"], c["count"], c["ended"]) == (1, -1399, -1399, 6, False)
    assert c["change"] == {"before": -1299, "since": back(2)}
    assert abs((date.fromisoformat(c["next"]) - TODAY).days) <= 5


def test_yearly_needs_more_than_coincidence(world, giro):
    book(world.conn, giro, [
        Booking(back(13), -8000, "HUK-COBURG", "Haftpflicht"), Booking(back(1), -8400, "HUK-COBURG", "Haftpflicht"),
        Booking(back(13), -5000, "Spielwaren Kaiser"), Booking(back(1), -5000, "Spielwaren Kaiser"),
    ])  # fmt: skip
    all_ = found(world.conn, world.anna_space)
    assert [(n, c["months"], c["monthly"]) for n, c in all_.items()] == [("Huk-coburg", 12, -700)]


def test_shopping_is_no_contract(world, giro):
    rows = [(str(TODAY - timedelta(days=n)), -2000 - n * 37 % 4000, "REWE Markt") for n in range(1, 200, 6)]
    rows += [(back(n), -3000 - n * 731 % 2500, "Aral Tankstelle") for n in range(1, 8)]
    book(world.conn, giro, rows)
    assert found(world.conn, world.anna_space) == {}


def test_two_policies_of_one_insurer(world, giro):
    rows = [Booking(back(n, 1), -2530, "Allianz Versicherung", "Hausrat", creditor_id="DE1") for n in range(1, 8)]
    rows += [Booking(back(n, 15), -9000, "Allianz Vers. AG", "Kfz", creditor_id="DE1") for n in (1, 4, 7)]
    book(world.conn, giro, rows)
    got = sorted((c["amount"], c["months"]) for c in contracts.listing(world.conn, [world.anna_space]))
    assert got == [(-9000, 3), (-2530, 1)]


def test_shops_behind_paypal_stay_apart(world, giro):
    rows = [
        Booking(back(n), -999, "PayPal Europe", "Ihr Einkauf bei Spotify", creditor_id="PP") for n in range(1, 6)
    ]
    rows += [Booking(back(n), -4000 - n * 900, "PayPal Europe", f"Ihr Einkauf bei Laden{n}") for n in range(1, 6)]
    book(world.conn, giro, rows)
    assert list(found(world.conn, world.anna_space)) == ["Spotify"]


def test_ended_and_stale(world, giro):
    book(world.conn, giro, [(back(n), -2990, "Fitnessstudio FitX") for n in range(5, 12)])
    c = found(world.conn, world.anna_space)["Fitnessstudio FitX"]
    assert c["ended"] and c["next"] is None
    # An account without fresh bookings says nothing about the end.
    other = world.account(world.anna_space, "Alt")
    book(world.conn, other, [(back(n), -990, "Podcast Abo") for n in range(5, 12)])
    c = found(world.conn, world.anna_space)["Podcast Abo"]
    assert not c["ended"] and c["next"] >= str(TODAY - timedelta(days=5))


def test_missing_month_and_weekends(world, giro):
    days = [back(n, d) for n, d in ((7, 1), (6, 3), (5, 2), (3, 1), (2, 1), (1, 3))]
    book(world.conn, giro, [(d, -98000, "Hausverwaltung Klein") for d in days])
    assert found(world.conn, world.anna_space)["Hausverwaltung Klein"]["months"] == 1


def test_salary_and_last_day_of_month(world, giro):
    book(
        world.conn,
        giro,
        [Booking(back(n, 31), 300000 + n * 9000, "Nordlicht GmbH", "GEHALT") for n in range(1, 7)],
    )
    c = found(world.conn, world.anna_space)["Nordlicht GmbH"]
    assert c["amount"] > 0 and not c["steady"]
    assert contracts.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_coming_only_this_month(world, giro):
    book(world.conn, giro, [(back(n, 28), -5000, "Telekom") for n in range(1, 6)])
    mine = [world.anna_space]
    names = [c["name"] for c in contracts.coming(world.conn, mine, contracts.find(world.conn, mine), mine)]
    assert names == (["Telekom"] if TODAY.day <= 28 + 5 else [])
